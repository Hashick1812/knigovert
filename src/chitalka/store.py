"""Где остановился, настройки и недавние книги: один JSON в папке пользователя."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

DEFAULT_SETTINGS = {"theme": "light", "size": 20, "font": "serif", "width": 40, "spacing": 1.55}
RECENT_LIMIT = 40


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "Chitalka"


def book_key(path: Path) -> str:
    """Ключ по содержимому: та же книга под другим именем или в другой папке помнит своё место."""
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Store:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or data_dir()
        self.file = self.folder / "state.json"
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            data = {}
        data.setdefault("settings", {})
        data.setdefault("books", {})
        data.setdefault("window", {})
        data["settings"] = {**DEFAULT_SETTINGS, **data["settings"]}
        return data

    def save(self) -> None:
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            temp = self.file.with_suffix(".tmp")
            temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temp, self.file)

    # --- Книги ---

    def book(self, key: str) -> dict:
        return self.data["books"].get(key, {})

    def opened(self, key: str, path: Path, title: str, authors: str) -> dict:
        entry = self.data["books"].setdefault(key, {})
        entry.update(path=str(path), title=title, authors=authors, opened=time.time())
        self._trim()
        self.save()
        return entry

    def position(self, key: str, block: int, percent: float) -> None:
        entry = self.data["books"].get(key)
        if entry is None:
            return
        entry["block"] = max(0, int(block))
        entry["percent"] = max(0.0, min(100.0, float(percent)))
        self.save()

    def recent(self) -> list[dict]:
        items = [dict(entry, key=key) for key, entry in self.data["books"].items() if entry.get("path")]
        items.sort(key=lambda entry: entry.get("opened", 0), reverse=True)
        return [entry for entry in items if Path(entry["path"]).exists()]

    def _trim(self) -> None:
        books = self.data["books"]
        if len(books) <= RECENT_LIMIT:
            return
        ordered = sorted(books, key=lambda key: books[key].get("opened", 0), reverse=True)
        for key in ordered[RECENT_LIMIT:]:
            del books[key]

    # --- Настройки и окно ---

    def settings(self) -> dict:
        return dict(self.data["settings"])

    def update_settings(self, values: dict) -> dict:
        allowed = {key: values[key] for key in DEFAULT_SETTINGS if key in values}
        self.data["settings"].update(allowed)
        self.save()
        return self.settings()

    def window(self) -> dict:
        return dict(self.data["window"])

    def set_window(self, width: int, height: int, maximized: bool) -> None:
        self.data["window"] = {"width": int(width), "height": int(height), "maximized": bool(maximized)}
        self.save()
