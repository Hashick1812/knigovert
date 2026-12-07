"""Локальный сервер окна: отдаёт страницу, книгу, картинки и запоминает место."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import unquote, urlparse

from knigovert.model import ConversionError
from knigovert.paths import FONTS_DIR

from . import APP_NAME
from .register import needs_register, register
from .render import Rendered, is_book_file, load
from .store import Store, book_key

if getattr(sys, "frozen", False):
    WEB_DIR = Path(getattr(sys, "_MEIPASS")) / "chitalka" / "web"
else:
    WEB_DIR = Path(__file__).resolve().parent / "web"

FONT_FILES = {
    "serif.ttf": "PT_Serif-Web-Regular.ttf",
    "serif-bold.ttf": "PT_Serif-Web-Bold.ttf",
    "serif-italic.ttf": "PT_Serif-Web-Italic.ttf",
    "serif-bolditalic.ttf": "PT_Serif-Web-BoldItalic.ttf",
    "sans.ttf": "PT_Sans-Web-Regular.ttf",
    "sans-bold.ttf": "PT_Sans-Web-Bold.ttf",
}
STATIC = {"reader.css": "text/css", "reader.js": "text/javascript", "icon.svg": "image/svg+xml"}


class Reader:
    """Состояние одного окна: какая книга открыта."""

    def __init__(self, store: Store):
        self.store = store
        self.lock = threading.Lock()
        self.current: Optional[Rendered] = None
        self.key = ""
        self.path: Optional[Path] = None
        self.error = ""
        self.pick_file: Optional[Callable[[], Optional[str]]] = None
        self.on_title: Optional[Callable[[str], None]] = None
        self.bring_to_front: Optional[Callable[[], None]] = None
        self.version = 0  # растёт, когда книгу сменили не со страницы: страница это замечает

    def hand_over(self, path: Optional[str]) -> bool:
        """Повторный запуск передал книгу: открываем её в этом окне и показываем окно."""
        ok = True
        if path and (self.path is None or Path(path) != self.path):
            ok = self.open(Path(path))
            self.version += 1
        if self.bring_to_front:
            threading.Thread(target=self.bring_to_front, daemon=True).start()
        return ok

    def open(self, path: Path) -> bool:
        path = Path(path)
        with self.lock:
            try:
                if not path.is_file():
                    raise ConversionError(f"Файл не найден: {path}")
                if not (is_book_file(path.name) or path.suffix.lower() == ".zip"):
                    raise ConversionError("Читалка открывает книги FB2 и FB2 в архиве ZIP.")
                rendered = load(path)
                key = book_key(path)
            except ConversionError as error:
                self.error = str(error)
                return False
            except Exception as error:  # файл битый так, как разбор не предусмотрел
                self.error = f"Не удалось открыть книгу: {error}"
                return False
            self.current, self.key, self.path, self.error = rendered, key, path, ""
            self.store.opened(key, path, rendered.title, rendered.authors)
        if self.on_title:
            self.on_title(window_title(rendered.title))
        return True

    def state(self) -> dict:
        book = None
        if self.current:
            entry = self.store.book(self.key)
            book = {
                "key": self.key,
                "title": self.current.title,
                "authors": self.current.authors,
                "toc": self.current.toc,
                "blocks": self.current.blocks,
                "block": entry.get("block", 0),
                "percent": entry.get("percent", 0),
                "path": str(self.path),
            }
        recent = [
            {k: entry.get(k) for k in ("key", "title", "authors", "percent", "path")}
            for entry in self.store.recent()
        ]
        # Ошибку показываем один раз, иначе она всплывала бы при каждом обновлении страницы.
        error, self.error = self.error, ""
        return {
            "settings": self.store.settings(), "book": book, "recent": recent, "error": error,
            "version": self.version, "can_register": needs_register(),
        }


def window_title(book_title: str) -> str:
    return f"{book_title} — {APP_NAME}"


def make_handler(reader: Reader, allowed_hosts: set[str]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args) -> None:  # noqa: A002 — без консоли писать некуда
            return

        def _host_ok(self) -> bool:
            # Защита от сторонних страниц, обращающихся к локальному порту через подменённое имя.
            if self.headers.get("Host", "") not in allowed_hosts:
                self.send_error(403)
                return False
            return True

        def _send(self, body: bytes, kind: str, status: int = 200, cache: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, status: int = 200) -> None:
            self._send(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length or length > 1 << 20:
                return {}
            try:
                data = json.loads(self.rfile.read(length))
            except ValueError:
                return {}
            return data if isinstance(data, dict) else {}

        def do_GET(self) -> None:
            if not self._host_ok():
                return
            route = unquote(urlparse(self.path).path)
            if route == "/":
                self._send((WEB_DIR / "reader.html").read_bytes(), "text/html; charset=utf-8")
            elif route.startswith("/static/") and route[8:] in STATIC:
                name = route[8:]
                self._send((WEB_DIR / name).read_bytes(), STATIC[name] + "; charset=utf-8")
            elif route.startswith("/fonts/") and route[7:] in FONT_FILES:
                self._send((FONTS_DIR / FONT_FILES[route[7:]]).read_bytes(), "font/ttf", cache=True)
            elif route == "/api/state":
                self._json(reader.state())
            elif route == "/api/version":
                self._json({"version": reader.version})
            elif route == "/api/book":
                current = reader.current
                if current is None:
                    self.send_error(404)
                else:
                    self._send(current.html.encode("utf-8"), "text/html; charset=utf-8")
            elif route.startswith("/img/"):
                current = reader.current
                image = current.book.images.get(route[5:]) if current and current.book else None
                if image is None:
                    self.send_error(404)
                else:
                    self._send(image.data, image.mime, cache=True)
            else:
                self.send_error(404)

        def do_POST(self) -> None:
            if not self._host_ok():
                return
            route = urlparse(self.path).path
            data = self._body()
            if route == "/api/pos":
                if reader.key and data.get("key") == reader.key:
                    try:
                        reader.store.position(reader.key, int(data.get("block", 0)), float(data.get("percent", 0)))
                    except (TypeError, ValueError):
                        pass
                self._json({"ok": True})
            elif route == "/api/settings":
                self._json(reader.store.update_settings(data))
            elif route == "/api/register":
                try:
                    self._json({"ok": True, "message": register()})
                except (OSError, SystemExit) as error:
                    self._json({"ok": False, "message": f"Не получилось: {error}"})
            elif route == "/api/handover":
                path = data.get("path")
                ok = reader.hand_over(path if isinstance(path, str) else None)
                self._json({"app": APP_NAME, "ok": ok})
            elif route == "/api/open":
                path = data.get("path")
                if data.get("dialog"):
                    path = reader.pick_file() if reader.pick_file else None
                    if not path:
                        self._json({"ok": False, "cancelled": True})
                        return
                if not path:
                    self._json({"ok": False, "error": "Не указан файл."})
                    return
                ok = reader.open(Path(path))
                self._json({"ok": ok, "error": reader.error})
            else:
                self.send_error(404)

    return Handler


def start_server(reader: Reader, port: int = 0):
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(reader, set()))
    actual = server.server_address[1]
    server.RequestHandlerClass = make_handler(reader, {f"127.0.0.1:{actual}", f"localhost:{actual}"})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, actual
