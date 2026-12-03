"""Формы книги на домашней ленте. Сервис книг подменён, Elasticsearch не нужен."""


BOOK_ID = "11111111-1111-4111-8111-111111111111"


class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _login(client):
    client.set_cookie("session", "test-session")


def _install_get(monkeypatch, books_result):
    """GET /internal/me подтверждает сессию. Список книг задаёт books_result."""
    import feed_service_app as feed_app

    calls = []

    def fake_get(url, cookies=None, timeout=None, params=None, **kwargs):
        calls.append({"url": url, "cookies": cookies, "timeout": timeout})
        if url == f"{feed_app.BOOKS_SERVICE_URL}/internal/books":
            if isinstance(books_result, Exception):
                raise books_result
            return books_result
        has_session = bool(cookies and cookies.get("session"))
        if not has_session:
            return _Response(401, {"error": "unauthorized"})
        return _Response(200, {"id": "7", "username": "reader"})

    monkeypatch.setattr(feed_app.requests, "get", fake_get)
    return calls


def test_home_shows_book_forms_when_books_return(client, monkeypatch):
    """Ответ внутреннего списка рисует три заголовка форм."""
    import feed_service_app as feed_app

    books = _Response(
        200,
        [
            {
                "id": BOOK_ID,
                "title": "Сказка",
                "chapters": [{"index": 0, "title": "Первая глава"}],
            }
        ],
    )
    calls = _install_get(monkeypatch, books)
    _login(client)

    page = client.get("/feed/home")
    html = page.get_data(as_text=True)

    assert page.status_code == 200
    assert "<legend>Опубликовать книгу</legend>" in html
    assert "<legend>Добавить главу</legend>" in html
    assert "<legend>Обновить главу</legend>" in html
    assert "Сказка" in html
    assert f'action="/books/{BOOK_ID}/chapters"' in html
    assert f'data-book="{BOOK_ID}"' in html
    assert "Нет книг" not in html

    book_calls = [
        call for call in calls if call["url"] == f"{feed_app.BOOKS_SERVICE_URL}/internal/books"
    ]
    assert len(book_calls) == 1
    assert book_calls[0]["timeout"] == 5
    assert book_calls[0]["cookies"].get("session") == "test-session"


def test_home_stays_up_when_books_request_fails(client, monkeypatch):
    """Сбой запроса книг не мешает открыть ленту и форму поста."""
    import feed_service_app as feed_app

    calls = _install_get(monkeypatch, feed_app.requests.RequestException("books down"))
    _login(client)

    page = client.get("/feed/home")
    html = page.get_data(as_text=True)

    assert page.status_code == 200
    assert "<legend>Создать пост</legend>" in html
    assert 'action="/feed/posts"' in html
    assert any(call["url"].endswith("/internal/books") for call in calls)
