import logging
import os
import time
import uuid

import requests
from flask import Flask, abort, flash, jsonify, redirect, render_template_string, request, send_file, url_for
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool

from books import Book, db, epub_path, remove_epub, write_epub
from database import build_database_uri
from epub import EpubError, add_chapter, parse_epub, update_chapter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Books] %(message)s",
)
logger = logging.getLogger(__name__)

AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://auth-backend:5000").rstrip("/")
FEED_SERVICE_URL = os.environ.get("FEED_SERVICE_URL", "http://feed-service:5000").rstrip("/")

# Потолок загрузки. Шлюз и так читает тело целиком, предел не даёт большому файлу занять память.
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
FEED_TIMEOUT_SECONDS = 5
FEED_HOME = "/feed/home"

def _engine_options(uri: str) -> dict:
    """SQLite в памяти — одна очередь соединений, иначе тесты не видят таблицы."""
    if uri.startswith("sqlite"):
        options: dict = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in uri:
            options["poolclass"] = StaticPool
        return options
    options = {"pool_pre_ping": True}
    if uri.startswith("postgresql"):
        options["connect_args"] = {"connect_timeout": 5}
    return options


app = Flask(__name__, static_url_path="/books/static", static_folder="static")
app.config["SECRET_KEY"] = "super-secret-key-for-sessions"
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

_database_uri = build_database_uri()
app.config["SQLALCHEMY_DATABASE_URI"] = _database_uri
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = _engine_options(_database_uri)
db.init_app(app)

# Читалка: static/epub.min.js — dist/epub.min.js из epubjs 0.3.93.
# Сборка ждёт глобальный JSZip и не кладёт его внутрь файла, поэтому рядом
# лежит jszip 3.7.1 (версия из package-lock той же поставки). Оба файла в образе.

HTML_PAGE = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{{ title }}</title>
</head>
<body style="font-family: Arial, sans-serif; margin: 40px;">
    <h2>{{ title }}</h2>
    <p>
        <a href="/feed/home">Домашняя лента</a>
        &nbsp;|&nbsp;
        <a href="/feed">Лента</a>
        &nbsp;|&nbsp;
        <a href="{{ url_for('books_index') }}">Книги</a>
        &nbsp;|&nbsp;
        <a href="/dashboard">Кабинет</a>
    </p>
    {% with messages = get_flashed_messages() %}
      {% if messages %}{% for msg in messages %}<p>{{ msg }}</p>{% endfor %}{% endif %}
    {% endwith %}
    {{ body|safe }}
</body>
</html>
"""

UPLOAD_FORM = """
<form method="POST" action="{{ url_for('upload_book') }}" enctype="multipart/form-data" style="margin: 0 0 16px;">
    <fieldset style="border: 1px solid #ccc; padding: 12px; margin: 0; width: 100%; box-sizing: border-box;">
        <legend>Загрузить EPUB</legend>
        <input type="file" name="file" accept=".epub,application/epub+zip" required>
        <button type="submit">Загрузить</button>
    </fieldset>
</form>
{% if books %}
<ul>
  {% for book in books %}
  <li>
    <a href="{{ url_for('book_page', book_id=book.id) }}">{{ book.title }}</a>
    {% if book.creator %} — {{ book.creator }}{% endif %}
  </li>
  {% endfor %}
</ul>
{% else %}
<p>Пока нет книг.</p>
{% endif %}
"""

BOOK_PAGE = """
{% if creator %}<p>{{ creator }}</p>{% endif %}
{% if author_username %}<p>Добавил {{ author_username }}</p>{% endif %}
{% if is_author %}
<form method="POST" action="{{ url_for('publish_book', book_id=book.id) }}" style="margin: 0 0 16px;">
    <fieldset style="border: 1px solid #ccc; padding: 12px; margin: 0; width: 100%; box-sizing: border-box;">
        <legend>Публикация</legend>
        <input type="text" name="text" placeholder="Короткий текст" style="width: 100%; box-sizing: border-box;"><br><br>
        <button type="submit">Опубликовать книгу</button>
    </fieldset>
</form>
{% endif %}
<!-- Адрес файла и стартовая глава приходят атрибутами: Jinja их экранирует, в скрипт строка не подставляется. -->
<div id="viewer" data-file="{{ file_url }}" data-href="{{ start_href }}" style="height: 100vh; border: 1px solid #ccc;"></div>
<h3>Оглавление</h3>
<ul>
  {% for chapter in chapters %}
  <li>
    <a href="{{ url_for('book_page', book_id=book.id, href=chapter.href) }}">{{ chapter.title }}</a>
    {% if is_author %}
    <form method="POST" action="{{ url_for('publish_chapter', book_id=book.id, index=chapter.index) }}" style="display: inline; margin-left: 8px;">
        <input type="text" name="text" placeholder="Короткий текст">
        <button type="submit">Опубликовать</button>
    </form>
    {% endif %}
  </li>
  {% endfor %}
</ul>
<script src="/books/static/jszip.min.js"></script>
<script src="/books/static/epub.min.js"></script>
<script>
(function () {
    var viewer = document.getElementById("viewer");
    var fileUrl = viewer.getAttribute("data-file");
    var startHref = viewer.getAttribute("data-href");
    var book = ePub(fileUrl);
    var rendition = book.renderTo(viewer, {width: "100%", height: "100%"});
    if (startHref) {
        rendition.display(startHref);
    } else {
        rendition.display();
    }
})();
</script>
"""


def init_db(retries: int = 1, delay: float = 2.0) -> None:
    """Создаёт таблицу book. Повторы закрывают паузу, пока PostgreSQL поднимается."""
    if app.config.get("_BOOKS_DB_READY"):
        return
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
            app.config["_BOOKS_DB_READY"] = True
            logger.info("Таблица book готова")
            return
        except OperationalError as exc:
            with app.app_context():
                db.session.rollback()
            if attempt == retries:
                logger.error(
                    "Не удалось инициализировать БД после %d попыток: %s",
                    retries,
                    exc,
                )
                raise
            logger.warning(
                "Сервер БД ещё не готов (попытка %d/%d): %s. Повтор через %.1f с...",
                attempt,
                retries,
                exc,
                delay,
            )
            time.sleep(delay)


def current_user():
    """Кто вошёл, решает сервис авторизации. Без сессии — None."""
    try:
        response = requests.get(
            f"{AUTH_SERVICE_URL}/internal/me",
            cookies=request.cookies,
            timeout=FEED_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        logger.error("Сервис авторизации недоступен: %s", exc)
        return None
    if response.status_code != 200:
        return None
    try:
        payload = response.json()
    except ValueError:
        logger.error("Некорректный ответ сервиса авторизации")
        return None
    if not isinstance(payload, dict) or payload.get("id") is None:
        return None
    return payload


def require_user():
    user = current_user()
    if user is None:
        return None, redirect("/login")
    return user, None


def render_page(title: str, body: str, **context):
    return render_template_string(
        HTML_PAGE,
        title=title,
        body=render_template_string(body, **context),
    )


def _book_or_404(book_id: str) -> Book:
    try:
        parsed = uuid.UUID(book_id)
    except ValueError:
        abort(404)
    book = db.session.get(Book, parsed)
    if book is None:
        abort(404)
    return book


def _chapter_or_404(book: Book, index: int) -> dict:
    for chapter in book.chapters or []:
        if chapter.get("index") == index:
            return chapter
    abort(404)


def _forbid_unless_author(user, book: Book) -> None:
    if str(user["id"]) != book.author_id:
        abort(403, description="Публиковать может только автор.")


def _post_text(raw: str | None, fallback: str) -> str:
    text = (raw or "").strip()
    return text or fallback


def _feed_payload(text: str, book: Book, chapter: dict | None = None) -> dict:
    payload = {
        "text": text,
        "book_id": str(book.id),
        "book_title": book.title,
    }
    if chapter is not None:
        # href только из сохранённого списка глав, не из формы.
        payload["chapter_href"] = chapter["href"]
        payload["chapter_title"] = chapter["title"]
    return payload


def _publish(
    book: Book,
    text: str,
    chapter: dict | None = None,
    *,
    redirect_to: str | None = None,
):
    """Книга уже в базе. Сбой ленты её не откатывает.

    redirect_to нужен формам с домашней ленты. Прежние маршруты публикации
    остаются на странице книги.
    """
    target = redirect_to or url_for("book_page", book_id=book.id)
    headers = {}
    cookie = request.headers.get("Cookie")
    if cookie:
        headers["Cookie"] = cookie
    try:
        response = requests.post(
            f"{FEED_SERVICE_URL}/internal/posts",
            json=_feed_payload(text, book, chapter),
            headers=headers,
            timeout=FEED_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        logger.error("Лента недоступна: %s", exc)
        flash("Книга сохранена, пост не создан.")
        return redirect(target)
    if response.status_code != 201:
        logger.error("Лента не создала пост: %s", response.status_code)
        flash("Книга сохранена, пост не создан.")
        return redirect(target)
    flash("Пост опубликован.")
    return redirect(target)


def _read_upload() -> bytes | None:
    """Файл из формы. None — сообщение уже показано, писать нечего."""
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash("Выберите файл EPUB.")
        return None
    return upload.read()


def _create_book(user, data: bytes) -> Book | None:
    """Та же проверка и запись, что у POST /books."""
    try:
        parsed = parse_epub(data)
    except EpubError as exc:
        logger.info("Файл отклонён: %s", exc)
        flash(str(exc))
        return None

    book_id = uuid.uuid4()
    try:
        filename = write_epub(book_id, data)
    except OSError:
        logger.exception("Не удалось записать файл книги")
        flash("Не удалось сохранить книгу.")
        return None
    book = Book(
        id=book_id,
        author_id=str(user["id"]),
        author_username=str(user.get("username") or ""),
        title=parsed["title"],
        creator=parsed["creator"],
        filename=filename,
        chapters=parsed["chapters"],
    )
    db.session.add(book)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        remove_epub(filename)
        logger.exception("Не удалось сохранить книгу")
        flash("Не удалось сохранить книгу.")
        return None

    logger.info("Книга %s сохранена", book_id)
    return book


def _read_book_bytes(book: Book) -> bytes:
    try:
        path = epub_path(book.filename)
    except ValueError:
        abort(404)
    if not os.path.isfile(path):
        logger.warning("Файл книги не найден: %s", path)
        abort(404)
    with open(path, "rb") as handle:
        return handle.read()


def _revised_book(original: bytes, rewrite):
    """Новый архив и повторный разбор. Слишком большой или битый файл не возвращается."""
    try:
        revised = rewrite(original)
    except EpubError as exc:
        logger.info("Глава отклонена: %s", exc)
        flash(str(exc))
        return None, None
    if len(revised) > MAX_UPLOAD_BYTES:
        flash("Файл больше 20 МиБ.")
        return None, None
    try:
        parsed = parse_epub(revised)
    except EpubError as exc:
        logger.info("Глава отклонена: %s", exc)
        flash(str(exc))
        return None, None
    return revised, parsed


def _save_revised_epub(book: Book, original: bytes, revised: bytes, chapters: list) -> bool:
    """Подменяет файл и список глав. При сбое базы возвращает прежние байты."""
    try:
        write_epub(book.id, revised)
    except OSError:
        logger.exception("Не удалось записать файл книги")
        return False
    book.chapters = chapters
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Не удалось сохранить главы книги")
        try:
            write_epub(book.id, original)
        except OSError:
            logger.exception("Не удалось вернуть прежний файл книги")
        return False
    return True


def _chapter_post_text(book: Book, chapter: dict) -> str:
    """Текст поста — короткая подпись. Поле text формы является телом главы."""
    return f"Глава: {book.title} — {chapter['title']}"


def _feed_home_upload() -> bool:
    """Слишком большой запрос с новых форм возвращается на ленту, не на /books."""
    path = request.path or ""
    if path == "/books/from-feed":
        return True
    parts = [part for part in path.split("/") if part]
    if len(parts) == 3 and parts[0] == "books" and parts[2] == "chapters":
        return True
    if (
        len(parts) == 4
        and parts[0] == "books"
        and parts[2] == "chapters"
        and parts[3].isdigit()
    ):
        return True
    return False


@app.before_request
def ensure_database():
    init_db()


@app.errorhandler(413)
def file_too_large(_error):
    if current_user() is None:
        return redirect("/login")
    flash("Файл больше 20 МиБ.")
    if _feed_home_upload():
        return redirect(FEED_HOME)
    return redirect(url_for("books_index"))


@app.route("/books", methods=["GET"])
def books_index():
    user, response = require_user()
    if response is not None:
        return response
    books = db.session.scalars(
        db.select(Book)
        .where(Book.author_id == str(user["id"]))
        .order_by(Book.created_at.desc())
    ).all()
    return render_page("Книги", UPLOAD_FORM, books=books)


@app.route("/books", methods=["POST"])
def upload_book():
    user, response = require_user()
    if response is not None:
        return response
    data = _read_upload()
    if data is None:
        return redirect(url_for("books_index"))
    book = _create_book(user, data)
    if book is None:
        return redirect(url_for("books_index"))
    flash("Книга загружена.")
    return redirect(url_for("book_page", book_id=book.id))


@app.route("/books/from-feed", methods=["POST"])
def upload_book_from_feed():
    """Та же загрузка, что POST /books, затем сразу публикация. Возврат на ленту."""
    user, response = require_user()
    if response is not None:
        return response
    data = _read_upload()
    if data is None:
        return redirect(FEED_HOME)
    book = _create_book(user, data)
    if book is None:
        return redirect(FEED_HOME)
    text = _post_text(request.form.get("text"), f"Книга: {book.title}")
    return _publish(book, text, redirect_to=FEED_HOME)


@app.route("/internal/books", methods=["GET"])
def internal_books():
    """Книги текущего автора для форм ленты. href наружу не отдаём."""
    user = current_user()
    if user is None:
        return jsonify({"error": "unauthorized"}), 401
    books = db.session.scalars(
        db.select(Book)
        .where(Book.author_id == str(user["id"]))
        .order_by(Book.created_at.desc())
    ).all()
    payload = []
    for book in books:
        chapters = []
        for chapter in book.chapters or []:
            chapters.append({
                "index": int(chapter["index"]),
                "title": chapter.get("title") or "",
            })
        payload.append({
            "id": str(book.id),
            "title": book.title,
            "chapters": chapters,
        })
    return jsonify(payload)


@app.route("/books/<book_id>")
def book_page(book_id):
    user, response = require_user()
    if response is not None:
        return response
    book = _book_or_404(book_id)
    return render_page(
        book.title,
        BOOK_PAGE,
        book=book,
        creator=book.creator,
        author_username=book.author_username,
        is_author=str(user["id"]) == book.author_id,
        chapters=book.chapters or [],
        file_url=url_for("book_file", book_id=book.id),
        start_href=request.args.get("href") or "",
    )


@app.route("/books/<book_id>/file")
def book_file(book_id):
    _user, response = require_user()
    if response is not None:
        return response
    book = _book_or_404(book_id)
    try:
        path = epub_path(book.filename)
    except ValueError:
        abort(404)
    if not os.path.isfile(path):
        logger.warning("Файл книги не найден: %s", path)
        abort(404)
    return send_file(path, mimetype="application/epub+zip")


@app.route("/books/<book_id>/publish", methods=["POST"])
def publish_book(book_id):
    user, response = require_user()
    if response is not None:
        return response
    book = _book_or_404(book_id)
    _forbid_unless_author(user, book)
    text = _post_text(request.form.get("text"), f"Книга: {book.title}")
    return _publish(book, text)


@app.route("/books/<book_id>/chapters/<int:index>/publish", methods=["POST"])
def publish_chapter(book_id, index):
    user, response = require_user()
    if response is not None:
        return response
    book = _book_or_404(book_id)
    _forbid_unless_author(user, book)
    chapter = _chapter_or_404(book, index)
    text = _post_text(
        request.form.get("text"),
        f"Глава: {book.title} — {chapter['title']}",
    )
    return _publish(book, text, chapter)


@app.route("/books/<book_id>/chapters", methods=["POST"])
def add_book_chapter(book_id):
    """Новая глава в файле автора и пост со ссылкой из разобранного архива."""
    user, response = require_user()
    if response is not None:
        return response
    book = _book_or_404(book_id)
    _forbid_unless_author(user, book)

    title = (request.form.get("title") or "").strip()
    chapter_text = request.form.get("text") or ""
    if not title or not chapter_text.strip():
        flash("Укажите название и текст главы.")
        return redirect(FEED_HOME)

    original = _read_book_bytes(book)
    revised, parsed = _revised_book(original, lambda data: add_chapter(data, title, chapter_text))
    if revised is None:
        return redirect(FEED_HOME)

    previous = {chapter.get("href") for chapter in (book.chapters or [])}
    fresh = [chapter for chapter in parsed["chapters"] if chapter.get("href") not in previous]
    if not fresh:
        flash("Не удалось сохранить главу.")
        return redirect(FEED_HOME)
    # href только из повторного разбора, не из полей формы.
    chapter = fresh[-1]
    if not _save_revised_epub(book, original, revised, parsed["chapters"]):
        flash("Не удалось сохранить главу.")
        return redirect(FEED_HOME)

    logger.info("В книгу %s добавлена глава %s", book.id, chapter["href"])
    return _publish(book, _chapter_post_text(book, chapter), chapter, redirect_to=FEED_HOME)


@app.route("/books/<book_id>/chapters/<int:index>", methods=["POST"])
def update_book_chapter(book_id, index):
    """Новый текст главы по сохранённому href. Адрес не меняется, пост создаётся заново."""
    user, response = require_user()
    if response is not None:
        return response
    book = _book_or_404(book_id)
    _forbid_unless_author(user, book)
    chapter = _chapter_or_404(book, index)

    chapter_text = request.form.get("text") or ""
    if not chapter_text.strip():
        flash("Укажите текст главы.")
        return redirect(FEED_HOME)

    stored_href = chapter["href"]
    original = _read_book_bytes(book)
    revised, parsed = _revised_book(
        original,
        lambda data: update_chapter(data, stored_href, chapter_text),
    )
    if revised is None:
        return redirect(FEED_HOME)

    refreshed = next(
        (item for item in parsed["chapters"] if item.get("href") == stored_href),
        None,
    )
    if refreshed is None:
        flash("Не удалось сохранить главу.")
        return redirect(FEED_HOME)
    if not _save_revised_epub(book, original, revised, parsed["chapters"]):
        flash("Не удалось сохранить главу.")
        return redirect(FEED_HOME)

    logger.info("В книге %s обновлена глава %s", book.id, stored_href)
    return _publish(book, _chapter_post_text(book, refreshed), refreshed, redirect_to=FEED_HOME)
