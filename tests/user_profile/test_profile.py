from flask_security import verify_password

from conftest import make_auth_client


def test_profile_requires_login(client):
    """Анонимного посетителя кабинет отправляет на страницу входа сервиса."""
    resp = client.get("/user/profile")
    assert resp.status_code == 302
    assert "/user/login" in resp.headers["Location"]


def test_profile_accessible_with_session(logged_in_client):
    resp = logged_in_client.get("/user/profile")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "zoe" in body
    assert "zoe@example.com" in body


def test_profile_shows_display_name_when_set(app, logged_in_client):
    from user_profile_service import db
    from user_profile_service.models import User

    with app.app_context():
        record = User.query.filter_by(username="zoe").first()
        record.display_name = "Zoe the Great"
        db.session.commit()

    resp = logged_in_client.get("/user/profile")
    assert "Zoe the Great" in resp.get_data(as_text=True)


def test_update_display_name(app, logged_in_client):
    resp = logged_in_client.post("/user/profile/display-name", data={"display_name": "Zoe"})
    assert resp.status_code == 200
    assert "Zoe" in resp.get_data(as_text=True)

    from user_profile_service.models import User

    with app.app_context():
        record = User.query.filter_by(username="zoe").first()
        assert record.display_name == "Zoe"


def test_update_display_name_publishes_event(logged_in_client):
    logged_in_client.post("/user/profile/display-name", data={"display_name": "Zoe"})
    logged_in_client.mock_publish.assert_called_once_with("zoe", "Zoe")


def test_update_display_name_rejects_empty(app, logged_in_client):
    logged_in_client.post("/user/profile/display-name", data={"display_name": "  "})

    from user_profile_service.models import User

    with app.app_context():
        record = User.query.filter_by(username="zoe").first()
        assert record.display_name is None
    logged_in_client.mock_publish.assert_not_called()


def test_display_name_update_requires_login(client):
    resp = client.post("/user/profile/display-name", data={"display_name": "Hacker"})
    assert resp.status_code == 302
    assert "/user/login" in resp.headers["Location"]


def test_change_password_page_available_for_user(logged_in_client):
    resp = logged_in_client.get("/user/change")
    assert resp.status_code == 200


def test_login_page_exists(client):
    """Стандартная страница входа Flask-Security доступна под префиксом /user."""
    assert client.get("/user/login").status_code == 200


def test_change_password_updates_hash_in_shared_table(app, logged_in_client):
    """Смена пароля в кабинете должна менять запись, которую читает auth-бэкенд."""
    resp = logged_in_client.post(
        "/user/change",
        data={
            "password": "password123",
            "new_password": "brand-new-password1",
            "new_password_confirm": "brand-new-password1",
        },
    )
    assert resp.status_code == 302

    from user_profile_service.models import User

    with app.app_context():
        record = User.query.filter_by(username="zoe").first()
        assert verify_password("brand-new-password1", record.password)


def test_cross_service_session_is_accepted(app):
    """Сессия, выданная auth-бэкендом, должна подходить сервису кабинета.

    Это ключевая проверка архитектуры: обе службы обязаны трактовать
    идентификатор пользователя одинаково.
    """
    _, auth_client = make_auth_client()

    auth_client.post(
        "/register",
        data={
            "username": "crossuser",
            "email": "cross@example.com",
            "password": "password123",
        },
    )
    login = auth_client.post("/login", data={"username": "crossuser", "password": "password123"})
    assert login.status_code == 302
    assert login.headers["Location"] == "/user/profile"

    session_cookie = auth_client.get_cookie("session")
    assert session_cookie is not None

    # Переносим cookie в клиент кабинета, как это сделал бы браузер через gateway.
    profile_client = app.test_client()
    profile_client.set_cookie("session", session_cookie.value, domain="localhost")
    resp = profile_client.get("/user/profile")
    assert resp.status_code == 200
    assert "crossuser" in resp.get_data(as_text=True)


def test_password_set_in_cabinet_works_in_auth_backend(logged_in_client):
    """Пароль, изменённый в кабинете, должен приниматься auth-бэкендом.

    Проверяет, что у сервисов общий формат хеша пароля.
    """
    logged_in_client.post(
        "/user/change",
        data={
            "password": "password123",
            "new_password": "changed-password1",
            "new_password_confirm": "changed-password1",
        },
    )

    _, auth_client = make_auth_client()
    resp = auth_client.post("/login", data={"username": "zoe", "password": "changed-password1"})
    assert resp.status_code == 302
    assert resp.headers["Location"] == "/user/profile"


def test_old_password_rejected_after_change(logged_in_client):
    """Старый пароль не должен оставаться рабочим после смены."""
    logged_in_client.post(
        "/user/change",
        data={
            "password": "password123",
            "new_password": "changed-password1",
            "new_password_confirm": "changed-password1",
        },
    )

    _, auth_client = make_auth_client()
    resp = auth_client.post("/login", data={"username": "zoe", "password": "password123"})
    assert resp.status_code == 200


def test_password_format_is_shared_between_services(app):
    """Запись, созданная через датастор, должна читаться auth-бэкендом."""
    from shared_auth import get_datastore

    with app.app_context():
        datastore = get_datastore()
        datastore.create_user(
            username="hashcheck",
            email="hash@example.com",
            password="some-password-1",
        )
        datastore.commit()

    auth_app, _ = make_auth_client()
    with auth_app.app_context():
        from flask_auth_service.models import User as AuthUser

        stored = AuthUser.query.filter_by(username="hashcheck").first()
        assert stored is not None
        assert verify_password("some-password-1", stored.password)
