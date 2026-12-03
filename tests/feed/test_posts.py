"""Внутренний книжный пост и обычный текстовый пост."""

BOOK_ID = "11111111-1111-4111-8111-111111111111"


def _login(client):
    client.set_cookie("session", "test-session")


def test_internal_posts_without_session_returns_401(client, mock_internal_me):
    """POST /internal/posts без сессии — 401, активность не создаётся."""
    response = client.post(
        "/internal/posts",
        json={"text": "Читайте", "book_id": BOOK_ID},
    )

    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"
    assert feed_activities() == []
    assert mock_internal_me
    assert mock_internal_me[0]["url"].endswith("/internal/me")
    assert mock_internal_me[0]["has_session"] is False


def test_internal_posts_with_session_stores_book_id(client):
    """С сессией в extra активности есть book_id."""
    _login(client)
    response = client.post(
        "/internal/posts",
        json={
            "text": "Читайте",
            "book_id": BOOK_ID,
            "book_title": "Сказка",
            "chapter_href": "chap.xhtml",
            "chapter_title": "Первая глава",
        },
    )

    assert response.status_code == 201
    assert response.get_json()["id"]
    activities = feed_activities()
    assert len(activities) == 1
    extra = activities[0].extra
    assert extra["book_id"] == BOOK_ID
    assert extra["book_title"] == "Сказка"
    assert extra["chapter_href"] == "chap.xhtml"
    assert extra["chapter_title"] == "Первая глава"
    assert extra["text"] == "Читайте"
    assert extra["username"] == "reader"


def test_plain_post_has_no_book_fields(client):
    """Обычный POST /feed/posts по-прежнему без книжных полей."""
    _login(client)
    response = client.post("/feed/posts", data={"text": "Обычный текст"})

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/feed/home")
    activities = feed_activities()
    assert len(activities) == 1
    extra = activities[0].extra
    assert extra["text"] == "Обычный текст"
    assert extra["username"] == "reader"
    assert "book_id" not in extra
    assert "book_title" not in extra
    assert "chapter_href" not in extra
    assert "chapter_title" not in extra


def test_card_contains_book_link(client):
    """В HTML карточки есть ссылка на книгу и главу."""
    _login(client)
    created = client.post(
        "/internal/posts",
        json={
            "text": "Читайте",
            "book_id": BOOK_ID,
            "book_title": "Сказка",
            "chapter_href": "chap.xhtml",
            "chapter_title": "Первая глава",
        },
    )
    assert created.status_code == 201

    page = client.get("/feed/home")
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert f'href="/books/{BOOK_ID}?href=chap.xhtml"' in html
    assert "Сказка — Первая глава" in html


def feed_activities():
    from feed_service_app import manager

    return manager.activities
