"""Клиент сервиса книг на SQLite в памяти. Пакет не устанавливается."""

import os
import sys
import tempfile
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[2] / "books-service"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["BOOKS_DIR"] = tempfile.mkdtemp(prefix="books-test-")

if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

import app as books_app  # noqa: E402
from books import Book, db  # noqa: E402

import pytest


@pytest.fixture
def client():
    books_app.app.config["TESTING"] = True
    books_app.app.config["PROPAGATE_EXCEPTIONS"] = True
    books_app.init_db()
    with books_app.app.app_context():
        db.session.execute(db.delete(Book))
        db.session.commit()
        db.session.remove()
    with books_app.app.test_client() as test_client:
        yield test_client


@pytest.fixture
def users():
    """Ответ GET /internal/me. None — гость."""
    state = {"user": None}
    return state


@pytest.fixture
def feed_calls():
    return []


@pytest.fixture(autouse=True)
def mock_auth_and_feed(monkeypatch, users, feed_calls):
    """Авторизация и лента ходят по HTTP. Здесь оба вызова подменены."""

    def fake_get(url, cookies=None, timeout=None, **kwargs):
        response = _response(401, {})
        user = users["user"]
        if user is not None:
            response = _response(200, user)
        return response

    def fake_post(url, json=None, headers=None, timeout=None, allow_redirects=None, **kwargs):
        feed_calls.append({"url": url, "json": json, "headers": headers})
        return _response(201, {"id": "post-1"})

    monkeypatch.setattr(books_app.requests, "get", fake_get)
    monkeypatch.setattr(books_app.requests, "post", fake_post)


def _response(status_code, payload):
    class Response:
        def __init__(self):
            self.status_code = status_code

        def json(self):
            return payload

    return Response()
