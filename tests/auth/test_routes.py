from unittest.mock import patch

from flask_auth_service.models import User


def _register(client, username, password="password123", email=None):
    return client.post(
        "/register",
        data={
            "username": username,
            "email": email or f"{username}@example.com",
            "password": password,
        },
    )


def test_register_get_returns_form(client):
    resp = client.get("/register")
    assert resp.status_code == 200
    assert "\u0420\u0435\u0433\u0438\u0441\u0442\u0440\u0430\u0446\u0438\u044f" in resp.get_data(
        as_text=True
    )


@patch("flask_auth_service.routes.publish_user_registered")
def test_register_post_success_redirects_to_login(mock_publish, app, client):
    resp = _register(client, "alice")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    with app.app_context():
        user = User.query.filter_by(username="alice").first()
        assert user is not None
        # Пароль хранится хешем Flask-Security, а не открытым текстом.
        assert user.password != "password123"
        assert user.password.startswith("$argon2")
        # Поля, обязательные для входа через Flask-Security.
        assert user.fs_uniquifier
        assert user.active is True
    mock_publish.assert_called_once_with("alice")


def test_register_duplicate_username_redirects_back(app, client):
    _register(client, "bob")
    resp = _register(client, "bob", password="password456", email="other@example.com")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/register")

    with app.app_context():
        assert User.query.filter_by(username="bob").count() == 1


def test_register_duplicate_email_redirects_back(app, client):
    _register(client, "carol", email="shared@example.com")
    resp = _register(client, "carol2", email="shared@example.com")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/register")

    with app.app_context():
        assert User.query.filter_by(email="shared@example.com").count() == 1


def test_register_does_not_publish_on_duplicate(app, client):
    _register(client, "dave")
    with patch("flask_auth_service.routes.publish_user_registered") as mock_publish:
        _register(client, "dave", email="dave2@example.com")
        mock_publish.assert_not_called()


def test_register_requires_all_fields(app, client):
    resp = client.post("/register", data={"username": "erin"})
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/register")
    with app.app_context():
        assert User.query.count() == 0


def test_login_success_redirects_to_profile(app, client):
    _register(client, "frank")
    resp = client.post("/login", data={"username": "frank", "password": "password123"})
    assert resp.status_code == 302
    # Кабинет обслуживает отдельный сервис.
    assert resp.headers["Location"] == "/user/profile"


def test_login_by_email(app, client):
    _register(client, "grace", email="grace@example.com")
    resp = client.post("/login", data={"username": "grace@example.com", "password": "password123"})
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/user/profile"


def test_login_wrong_password_returns_form_with_error(app, client):
    _register(client, "heidi")
    resp = client.post("/login", data={"username": "heidi", "password": "wrong"})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "\u041d\u0435\u0432\u0435\u0440\u043d\u044b\u0439 \u043b\u043e\u0433\u0438\u043d" in body


def test_login_unknown_user_flashes_error(client):
    resp = client.post("/login", data={"username": "nobody", "password": "x"})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "\u041d\u0435\u0432\u0435\u0440\u043d\u044b\u0439 \u043b\u043e\u0433\u0438\u043d" in body


def test_login_stores_uniquifier_in_session(app, client):
    """В сессию должен попасть `fs_uniquifier`, а не числовой id.

    Именно по этому значению пользователя находит сервис личного кабинета.
    """
    _register(client, "ivan")
    with app.app_context():
        expected = User.query.filter_by(username="ivan").first().fs_uniquifier

    client.post("/login", data={"username": "ivan", "password": "password123"})
    with client.session_transaction() as sess:
        assert sess["_user_id"] == expected


def test_logout_clears_session(app, client):
    _register(client, "judy")
    client.post("/login", data={"username": "judy", "password": "password123"})
    with client.session_transaction() as sess:
        assert "_user_id" in sess

    resp = client.get("/logout")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_dashboard_route_removed(client):
    """Старый кабинет переехал в отдельный сервис."""
    assert client.get("/dashboard").status_code == 404
