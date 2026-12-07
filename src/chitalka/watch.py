"""Фоновое слежение за папкой «Загрузки»: новая книга FB2 сразу открывается в Читалке."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from .render import is_book_file

POLL_SECONDS = 1.0
DOWNLOADS_ID = "{374DE290-123F-4565-9164-39C4925E467B}"


def downloads_folder() -> Path:
    """Настоящая папка загрузок: её можно перенести на другой диск в свойствах папки."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

        guid = GUID()
        ctypes.oledll.ole32.CLSIDFromString(DOWNLOADS_ID, ctypes.byref(guid))
        pointer = ctypes.c_wchar_p()
        try:
            ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(pointer))
            if pointer.value:
                return Path(pointer.value)
        except OSError:
            pass
        finally:
            ctypes.windll.ole32.CoTaskMemFree(pointer)
    return Path.home() / "Downloads"


def reader_command(book: Path) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, str(book)]
    return [sys.executable, "-m", "chitalka", str(book)]


def _single_watcher() -> object | None:
    """Второй экземпляр слежения не нужен: держим именованный объект Windows."""
    if sys.platform != "win32":
        return object()
    import ctypes

    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\ChitalkaDownloadsWatch")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def _books(folder: Path) -> dict[str, tuple[int, float]]:
    found = {}
    try:
        for entry in folder.iterdir():
            if is_book_file(entry.name):
                try:
                    stat = entry.stat()
                except OSError:
                    continue
                found[entry.name] = (stat.st_size, stat.st_mtime)
    except OSError:
        pass
    return found


class Watcher:
    """Отдельно от цикла, чтобы проверять логику без ожидания."""

    def __init__(self, folder: Path, launch):
        self.folder = folder
        self.launch = launch
        self.seen = _books(folder)  # что лежало до запуска, не открываем
        self.pending: dict[str, tuple[int, float]] = {}

    def tick(self) -> list[Path]:
        opened = []
        current = _books(self.folder)
        for name, info in current.items():
            if self.seen.get(name) == info:
                continue
            if self.pending.get(name) == info and info[0] > 0:
                # Размер не менялся между проверками: браузер дописал файл.
                path = self.folder / name
                try:
                    with path.open("rb"):
                        pass
                except OSError:
                    continue
                self.seen[name] = info
                self.pending.pop(name, None)
                self.launch(path)
                opened.append(path)
            else:
                self.pending[name] = info
        for name in list(self.seen):
            if name not in current:
                del self.seen[name]
        return opened


def watch() -> int:
    guard = _single_watcher()
    if guard is None:
        return 0
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    watcher = Watcher(downloads_folder(), lambda path: subprocess.Popen(reader_command(path), creationflags=flags, close_fds=True))
    while True:
        time.sleep(POLL_SECONDS)
        if not watcher.folder.exists():
            watcher.folder = downloads_folder()
            continue
        try:
            watcher.tick()
        except Exception:
            # Слежение должно жить, что бы ни случилось с одним файлом.
            time.sleep(5)
