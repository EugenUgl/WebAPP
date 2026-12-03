"""Модель книги и файл EPUB на диске. К базе пользователей сервис не подключается."""

import datetime
import logging
import os
import uuid

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Uuid

logger = logging.getLogger(__name__)

db = SQLAlchemy()


def books_dir() -> str:
    """Каталог файлов. В контейнере это том, по умолчанию /data/books."""
    return os.environ.get("BOOKS_DIR", "/data/books")


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Book(db.Model):
    """Книга. author_id — копия на момент загрузки, без внешнего ключа на пользователей."""

    __tablename__ = "book"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    author_id = db.Column(db.String(64), nullable=False, index=True)
    author_username = db.Column(db.String(255), nullable=False)
    title = db.Column(db.Text, nullable=False)
    creator = db.Column(db.Text, nullable=False, default="")
    filename = db.Column(db.String(255), nullable=False)
    chapters = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)


def write_epub(book_id: uuid.UUID, data: bytes) -> str:
    """Кладёт байты в BOOKS_DIR/<uuid>.epub. Исходное имя клиента в путь не входит."""
    directory = books_dir()
    os.makedirs(directory, exist_ok=True)
    filename = f"{book_id}.epub"
    path = os.path.join(directory, filename)
    temporary = f"{path}.part"
    try:
        with open(temporary, "wb") as handle:
            handle.write(data)
        os.replace(temporary, path)
    except Exception:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return filename


def epub_path(filename: str) -> str:
    base = os.path.basename(filename)
    if not base or base != filename or not base.endswith(".epub"):
        raise ValueError("Некорректное имя файла книги")
    return os.path.join(books_dir(), base)


def remove_epub(filename: str) -> None:
    try:
        os.remove(epub_path(filename))
    except OSError as exc:
        logger.warning("Не удалось удалить файл книги: %s", exc)
