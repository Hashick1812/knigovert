"""Книга → страница для чтения. Разбор FB2 общий с Книговёртом."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from knigovert.formats import fb2
from knigovert.formats.markup import blocks_to_html, esc
from knigovert.model import Book, book_title, prepare_for_write

BOOK_SUFFIX_RE = re.compile(r"\.fb2(\.zip)?$|\.zip$", re.IGNORECASE)


def is_book_file(name: str) -> bool:
    lower = name.lower()
    return lower.endswith(".fb2") or lower.endswith(".fb2.zip")


@dataclass
class Rendered:
    title: str
    authors: str
    html: str
    toc: list[dict] = field(default_factory=list)
    blocks: int = 0
    book: Book | None = None


def load(path: Path) -> Rendered:
    """Читает FB2 или FB2 в архиве и собирает страницу. Ошибки — knigovert.model.ConversionError."""
    return render(fb2.read(path))


def render(source: Book) -> Rendered:
    book = prepare_for_write(source)
    image_src = lambda image_id: f"/img/{image_id}"
    note_href = lambda label: f"#note{label}"
    title = book_title(book)
    authors = ", ".join(book.meta.authors)

    parts: list[str] = ['<header class="book-head">']
    if book.meta.cover_id:
        parts.append(f'<p class="cover"><img src="{image_src(book.meta.cover_id)}" alt=""/></p>')
    parts.append(f'<h1 class="book-title">{esc(title)}</h1>')
    if authors:
        parts.append(f'<p class="book-author">{esc(authors)}</p>')
    parts.append("</header>")

    toc: list[dict] = []
    counter = 0
    for index, chapter in enumerate(book.chapters):
        parts.append(f'<section class="chapter" id="ch{index}">')
        if chapter.title:
            level = min(chapter.level + 1, 6)
            parts.append(f'<h{level} class="chapter-title">{esc(chapter.title)}</h{level}>')
            toc.append({"id": f"ch{index}", "title": chapter.title, "level": chapter.level})
        lines = blocks_to_html(chapter.blocks, book, image_src, note_href, numbered_from=counter)
        counter += len(chapter.blocks)
        parts.extend(lines)
        parts.append("</section>")

    if book.notes:
        parts.append('<section class="notes" id="notes"><h2 class="chapter-title">Примечания</h2>')
        for note in book.notes.values():
            inner = "".join(blocks_to_html(note.blocks, book, image_src, note_href))
            parts.append(
                f'<aside class="note" id="note{esc(note.label)}"><span class="note-label">{esc(note.label)}</span>'
                f"{inner}</aside>"
            )
        parts.append("</section>")
        toc.append({"id": "notes", "title": "Примечания", "level": 1})

    return Rendered(title=title, authors=authors, html="\n".join(parts), toc=toc, blocks=counter, book=book)


def display_name(path: Path) -> str:
    return BOOK_SUFFIX_RE.sub("", path.name)
