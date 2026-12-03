"""Маршруты books-service. Сессия — ответ авторизации, пост ленты подменён."""

import uuid
import xml.etree.ElementTree as ET
import zipfile
from io import BytesIO

from books import Book, db
from epub import parse_epub
from sample_epub import build_minimal_epub

import app as books_app


STORED_HREF = "chap.xhtml"
CLIENT_HREF = "evil.xhtml"


def _login(users, user_id, username):
    users["user"] = {"id": user_id, "username": username}


def _upload(client, users, payload):
    _login(users, "author-1", "writer")
    response = client.post(
        "/books",
        data={"file": (BytesIO(payload), "client-name.epub")},
    )
    assert response.status_code == 302, response.get_data(as_text=True)
    location = response.headers["Location"]
    assert location.startswith("/books/")
    assert location != "/books"
    return location.rsplit("/", 1)[-1]


def test_guest_is_redirected_to_login(client):
    """Гость с /books уходит на /login."""
    page = client.get("/books")
    assert page.status_code == 302
    assert page.headers["Location"] == "/login"

    upload = client.post(
        "/books",
        data={"file": (BytesIO(b"nope"), "a.epub")},
    )
    assert upload.status_code == 302
    assert upload.headers["Location"] == "/login"


def test_author_upload_saves_book(client, users):
    """Автор сохраняет книгу: строка в базе и файл на диске."""
    payload = build_minimal_epub()
    book_id = _upload(client, users, payload)

    with books_app.app.app_context():
        stored = db.session.get(Book, uuid.UUID(book_id))
        assert stored is not None
        assert stored.title == "Сказка"
        assert stored.author_id == "author-1"
        assert stored.filename == f"{stored.id}.epub"
        assert stored.chapters[0]["href"] == STORED_HREF

    _login(users, "author-1", "writer")
    downloaded = client.get(f"/books/{book_id}/file")
    assert downloaded.status_code == 200
    assert downloaded.mimetype == "application/epub+zip"
    assert downloaded.get_data() == payload


def test_other_user_can_read_file_but_not_publish(client, users, feed_calls):
    """Чужой вошедший читает файл, публикация ему запрещена."""
    book_id = _upload(client, users, build_minimal_epub())
    feed_calls.clear()
    _login(users, "reader-2", "reader")

    downloaded = client.get(f"/books/{book_id}/file")
    assert downloaded.status_code == 200
    assert downloaded.mimetype == "application/epub+zip"

    books_app.app.config["PROPAGATE_EXCEPTIONS"] = False
    book_post = client.post(f"/books/{book_id}/publish", data={"text": "чужой пост"})
    chapter_post = client.post(
        f"/books/{book_id}/chapters/0/publish",
        data={"text": "чужая глава", "href": CLIENT_HREF},
    )
    assert book_post.status_code == 403
    assert chapter_post.status_code == 403
    assert feed_calls == []


def test_publish_chapter_sends_stored_href(client, users, feed_calls):
    """Публикация главы берёт href из сохранённого списка, не из запроса клиента."""
    book_id = _upload(client, users, build_minimal_epub())
    feed_calls.clear()
    _login(users, "author-1", "writer")

    response = client.post(
        f"/books/{book_id}/chapters/0/publish?href={CLIENT_HREF}",
        data={
            "text": "Смотрите",
            "href": CLIENT_HREF,
            "chapter_href": "also-evil.xhtml",
        },
    )
    assert response.status_code == 302
    assert len(feed_calls) == 1
    posted = feed_calls[0]
    assert posted["url"] == "http://feed-service:5000/internal/posts"
    assert posted["json"]["book_id"] == book_id
    assert posted["json"]["chapter_href"] == STORED_HREF
    assert posted["json"]["chapter_href"] != CLIENT_HREF
    assert posted["json"]["chapter_title"] == "Первая глава"
    assert posted["json"]["text"] == "Смотрите"


def test_guest_new_posts_redirect_to_login(client):
    """Гость с трёх новых POST уходит на /login."""
    book_id = "11111111-1111-4111-8111-111111111111"
    paths = (
        "/books/from-feed",
        f"/books/{book_id}/chapters",
        f"/books/{book_id}/chapters/0",
    )
    for path in paths:
        response = client.post(path, data={"title": "Глава", "text": "Текст"})
        assert response.status_code == 302
        assert response.headers["Location"] == "/login"


def test_other_user_cannot_change_chapters(client, users, feed_calls):
    """Чужой автор получает 403, байты файла остаются прежними."""
    payload = build_minimal_epub()
    book_id = _upload(client, users, payload)
    feed_calls.clear()
    _login(users, "reader-2", "reader")
    books_app.app.config["PROPAGATE_EXCEPTIONS"] = False

    added = client.post(
        f"/books/{book_id}/chapters",
        data={"title": "Чужая", "text": "Чужой текст", "href": CLIENT_HREF},
    )
    updated = client.post(
        f"/books/{book_id}/chapters/0",
        data={"text": "Чужой текст", "href": CLIENT_HREF},
    )
    assert added.status_code == 403
    assert updated.status_code == 403
    assert feed_calls == []

    downloaded = client.get(f"/books/{book_id}/file")
    assert downloaded.status_code == 200
    assert downloaded.get_data() == payload


def test_author_add_chapter_sends_archive_href(client, users, feed_calls):
    """В ленту уходит href из архива. text — тело главы, пост — короткая подпись."""
    book_id = _upload(client, users, build_minimal_epub())
    feed_calls.clear()
    _login(users, "author-1", "writer")
    body = "Строка с <знаком>"

    response = client.post(
        f"/books/{book_id}/chapters",
        data={"title": "Вторая", "text": body, "href": CLIENT_HREF},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/feed/home"
    assert len(feed_calls) == 1
    posted = feed_calls[0]
    assert posted["url"] == "http://feed-service:5000/internal/posts"

    downloaded = client.get(f"/books/{book_id}/file")
    parsed = parse_epub(downloaded.get_data())
    added = [chapter for chapter in parsed["chapters"] if chapter["href"] != STORED_HREF]
    assert len(added) == 1
    assert posted["json"]["chapter_href"] == added[0]["href"]
    assert posted["json"]["chapter_href"] != CLIENT_HREF
    assert posted["json"]["chapter_href"].startswith("chapter-")
    assert posted["json"]["chapter_title"] == "Вторая"
    assert posted["json"]["text"] == "Глава: Сказка — Вторая"
    assert posted["json"]["text"] != body

    with zipfile.ZipFile(BytesIO(downloaded.get_data())) as archive:
        page = archive.read(added[0]["href"])
    assert body in "".join(ET.fromstring(page).itertext())


def test_author_update_chapter_keeps_href_and_creates_post(client, users, feed_calls):
    """Обновление оставляет прежний href и всё равно создаёт пост."""
    book_id = _upload(client, users, build_minimal_epub())
    feed_calls.clear()
    _login(users, "author-1", "writer")
    body = "Обновлённый абзац"

    response = client.post(
        f"/books/{book_id}/chapters/0",
        data={"text": body, "href": CLIENT_HREF, "title": "Подмена"},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/feed/home"
    assert len(feed_calls) == 1
    posted = feed_calls[0]
    assert posted["json"]["chapter_href"] == STORED_HREF
    assert posted["json"]["chapter_href"] != CLIENT_HREF
    assert posted["json"]["text"] == "Глава: Сказка — Первая глава"
    assert posted["json"]["text"] != body

    downloaded = client.get(f"/books/{book_id}/file")
    parsed = parse_epub(downloaded.get_data())
    assert [chapter["href"] for chapter in parsed["chapters"]] == [STORED_HREF]
    with zipfile.ZipFile(BytesIO(downloaded.get_data())) as archive:
        page = archive.read(STORED_HREF)
    text = "".join(ET.fromstring(page).itertext())
    assert body in text
    assert "Текст" not in text


def test_from_feed_saves_publishes_and_returns_home(client, users, feed_calls):
    """POST /books/from-feed сохраняет книгу, публикует её и возвращает на ленту."""
    _login(users, "author-1", "writer")
    response = client.post(
        "/books/from-feed",
        data={
            "file": (BytesIO(build_minimal_epub()), "client-name.epub"),
            "text": "Анонс сказки",
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/feed/home"
    assert len(feed_calls) == 1
    posted = feed_calls[0]
    assert posted["url"] == "http://feed-service:5000/internal/posts"
    assert posted["json"]["text"] == "Анонс сказки"
    assert posted["json"]["book_title"] == "Сказка"
    assert "chapter_href" not in posted["json"]

    with books_app.app.app_context():
        stored = db.session.scalars(db.select(Book)).all()
    assert len(stored) == 1
    assert str(stored[0].id) == posted["json"]["book_id"]
    assert stored[0].title == "Сказка"
    assert stored[0].author_id == "author-1"
