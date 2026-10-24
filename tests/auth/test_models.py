import pytest
from flask_auth_service.models import User
from flask_security import verify_password
from shared_auth import create_user, get_datastore
from sqlalchemy.exc import IntegrityError


def _make_user(**overrides):
    """Создать пользователя так же, как это делает маршрут регистрации."""
    params = {"username": "alice", "email": "alice@example.com", "password": "password123"}
    params.update(overrides)
    return create_user(get_datastore(), **params)


def test_create_user(app):
    """Создание пользователя через датастор сохраняет запись в БД.

    Датастор обязателен: он проставляет `active` и `fs_uniquifier`, без которых
    запись не пройдёт проверки NOT NULL.
    """
    with app.app_context():
        user = _make_user()
        get_datastore().commit()

        assert user.id is not None
        assert User.query.count() == 1


def test_username_is_unique(app):
    """Повторный username нарушает уникальность."""
    with app.app_context():
        datastore = get_datastore()
        _make_user()
        datastore.commit()

        _make_user(email="other@example.com")
        with pytest.raises(IntegrityError):
            datastore.commit()
        datastore.db.session.rollback()


def test_email_is_unique(app):
    """Email также уникален: он участвует во входе."""
    with app.app_context():
        datastore = get_datastore()
        _make_user()
        datastore.commit()

        _make_user(username="alice2")
        with pytest.raises(IntegrityError):
            datastore.commit()
        datastore.db.session.rollback()


def test_password_is_stored_hashed(app):
    """Пароль не хранится в открытом виде и проверяется Flask-Security."""
    with app.app_context():
        user = _make_user()
        get_datastore().commit()

        assert user.password != "password123"
        assert verify_password("password123", user.password) is True
        assert verify_password("wrong-password", user.password) is False


def test_user_has_identity_required_by_flask_security(app):
    """Датастор проставляет поля, нужные Flask-Security для сессии."""
    with app.app_context():
        user = _make_user()
        get_datastore().commit()

        # fs_uniquifier попадает в сессию и по нему пользователя находит кабинет.
        assert user.fs_uniquifier
        assert user.active is True


def test_find_user_by_username_and_email(app):
    """Вход возможен и по логину, и по email."""
    with app.app_context():
        datastore = get_datastore()
        _make_user()
        datastore.commit()

        assert datastore.find_user(username="alice") is not None
        assert datastore.find_user(email="alice@example.com") is not None


def test_plain_create_user_would_store_password_in_clear(app):
    """Регрессия: `datastore.create_user` сохраняет пароль как есть.

    Тест фиксирует причину, по которой используется обёртка `create_user`
    из `shared_auth`: прямой вызов датастора не хеширует пароль.
    """
    with app.app_context():
        raw = get_datastore().create_user(
            username="unsafe", email="unsafe@example.com", password="password123"
        )
        get_datastore().commit()

        assert raw.password == "password123"
