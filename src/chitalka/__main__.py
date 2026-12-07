"""Запуск: `Chitalka.exe книга.fb2`, `--watch` (следить за Загрузками), `--register` (связать с FB2)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import APP_NAME, winapi
from .server import Reader, start_server, window_title
from .store import Store, data_dir

BACKGROUNDS = {"light": "#FBFAF7", "sepia": "#F4ECD8", "dark": "#19191B"}
INSTANCE_FILE = "instance.json"


# --- Одно окно на всех: повторный запуск передаёт книгу уже открытому окну ---


def _instance_path() -> Path:
    return data_dir() / INSTANCE_FILE


def hand_over(path: Path | None) -> bool:
    """True, если окно уже открыто и книга передана ему."""
    try:
        info = json.loads(_instance_path().read_text(encoding="utf-8"))
        port, pid = int(info["port"]), int(info["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if sys.platform == "win32":
        import ctypes

        # Запущенный щелчком процесс вправе вывести на передний план окно другого процесса.
        ctypes.windll.user32.AllowSetForegroundWindow(pid)
    body = json.dumps({"path": str(path) if path else None, "focus": True}).encode("utf-8")
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/handover", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read()).get("app") == APP_NAME
    except (OSError, ValueError):
        return False


def _claim_instance(port: int) -> None:
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    _instance_path().write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")


def _release_instance(port: int) -> None:
    try:
        info = json.loads(_instance_path().read_text(encoding="utf-8"))
        if int(info.get("port", 0)) == port and int(info.get("pid", 0)) == os.getpid():
            _instance_path().unlink()
    except (OSError, ValueError, TypeError):
        pass


# --- Окно ---


def run_window(reader: Reader, store: Store, url: str, title: str) -> bool:
    try:
        import webview

        if sys.platform == "win32":
            from webview.platforms import winforms

            if not winforms.is_chromium:
                return False
    except Exception:
        return False

    saved = store.window()
    window = webview.create_window(
        title,
        url,
        width=saved.get("width", 1000),
        height=saved.get("height", 820),
        maximized=saved.get("maximized", False),
        min_size=(480, 420),
        text_select=True,
        background_color=BACKGROUNDS.get(str(store.settings().get("theme")), "#FBFAF7"),
    )
    size = {"width": saved.get("width", 1000), "height": saved.get("height", 820), "maximized": saved.get("maximized", False)}

    def on_resized(width, height):
        if not size["maximized"]:
            size["width"], size["height"] = width, height

    def on_maximized():
        size["maximized"] = True

    def on_restored():
        size["maximized"] = False

    def on_closing():
        store.set_window(size["width"], size["height"], size["maximized"])
        return True

    def pick_file():
        result = window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=str(Path.home() / "Downloads"),
            file_types=("Книги FB2 (*.fb2;*.zip)", "Все файлы (*.*)"),
        )
        return result[0] if result else None

    # Новую книгу страница замечает сама (опрашивает сервер), поэтому из других потоков
    # окно трогаем только через winapi: методы pywebview оттуда иногда блокируют программу.
    reader.pick_file = pick_file
    reader.on_title = winapi.set_title
    reader.bring_to_front = winapi.bring_to_front
    window.events.resized += on_resized
    window.events.maximized += on_maximized
    window.events.restored += on_restored
    window.events.closing += on_closing
    window.events.shown += lambda: threading.Thread(target=winapi.bring_to_front, daemon=True).start()
    try:
        webview.start(private_mode=False, storage_path=str(data_dir() / "webview"))
        return True
    except Exception:
        reader.pick_file = None
        return False


def open_reader(path: Path | None, use_browser: bool = False) -> int:
    if hand_over(path):
        return 0
    store = Store()
    reader = Reader(store)
    title = APP_NAME
    if path is not None and reader.open(path) and reader.current:
        title = window_title(reader.current.title)
    server, port = start_server(reader)
    _claim_instance(port)
    url = f"http://127.0.0.1:{port}/"
    try:
        if use_browser or not run_window(reader, store, url, title):
            webbrowser.open(url)
            while True:
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        _release_instance(port)
        server.shutdown()
    return 0


def _say(message: str) -> None:
    """У собранной программы нет консоли: сообщение показываем окошком."""
    if sys.stdout is not None:
        print(message, flush=True)
    elif sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x40)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="chitalka", description=f"{APP_NAME}: книги FB2 без интернета")
    parser.add_argument("book", nargs="?", help="файл .fb2 или .fb2.zip")
    parser.add_argument("--watch", action="store_true", help="следить за папкой Загрузки и открывать новые книги")
    parser.add_argument("--register", action="store_true", help="открывать FB2 Читалкой и следить за Загрузками")
    parser.add_argument("--unregister", action="store_true", help="убрать связь с FB2 и слежение")
    parser.add_argument("--browser", action="store_true", help="открыть в браузере вместо окна")
    args = parser.parse_args(argv)

    if args.register or args.unregister:
        from .register import register, unregister

        try:
            message = register() if args.register else unregister()
        except SystemExit as error:
            message = str(error)
        _say(message)
        return 0
    if args.watch:
        from .watch import watch

        return watch()
    return open_reader(Path(args.book) if args.book else None, args.browser)


if __name__ == "__main__":
    sys.exit(main())
