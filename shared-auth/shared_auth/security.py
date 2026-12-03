import os

from flask import Flask, redirect
from flask_security import Security, SQLAlchemyUserDatastore
from flask_security.core import RoleMixin

from .database import build_database_uri
from .models import User, db

# Тот же секрет, что сейчас зашит в сервисе авторизации.
# Docker Compose и Aspire могут задать переменную; если её нет,
# оба процесса получают одно значение и открывают одну сессию.
DEFAULT_SECRET_KEY = "super-secret-key-for-sessions"

# Соль токенов Flask-Security. Хеш пароля её не использует:
# пароль остаётся в password_hash и считается werkzeug (scrypt).
DEFAULT_PASSWORD_SALT = "super-secret-password-salt"

# Имя cookie сессии Flask задано явно, чтобы авторизация и кабинет
# выставили одну и ту же cookie. Путь «/» нужен, чтобы cookie уходила
# и на /login, и на /dashboard.
SESSION_COOKIE_NAME = "session"
SESSION_COOKIE_PATH = "/"


class _RoleStub(RoleMixin):
    """Заглушка для SQLAlchemyUserDatastore.

    Таблица ролей Flask-Security не создаётся. Владелец и администратор —
    колонки is_owner и is_admin модели User.
    """

    name = ""


def _guest_to_login(mechanisms=None, headers=None):
    """Гостя отправляет на /login. Маршрут обслуживает авторизация, не этот пакет."""
    return redirect("/login")


def configure_app(app: Flask) -> str:
    """Общие секреты, cookie сессии и URI базы usersdb.

    Возвращает выбранный URI. Схему БД не создаёт и не мигрирует.
    """
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", DEFAULT_SECRET_KEY)
    app.config["SECURITY_PASSWORD_SALT"] = os.environ.get(
        "SECURITY_PASSWORD_SALT", DEFAULT_PASSWORD_SALT
    )
    app.config["SESSION_COOKIE_NAME"] = SESSION_COOKIE_NAME
    app.config["SESSION_COOKIE_PATH"] = SESSION_COOKIE_PATH
    # Хеши пишет авторизация через werkzeug. Схема нужна только для старта библиотеки.
    app.config["SECURITY_PASSWORD_HASH"] = "plaintext"
    app.config["SECURITY_PASSWORD_SINGLE_HASH"] = True
    app.config["SECURITY_DEPRECATED_PASSWORD_SCHEMES"] = []
    # Формы Flask-Security не используются, поэтому модуль nh3 для логина не нужен.
    app.config["SECURITY_USERNAME_ENABLE"] = False
    app.config["SECURITY_REGISTERABLE"] = False
    app.config["SECURITY_SEND_REGISTER_EMAIL"] = False
    app.config["SECURITY_RECOVERABLE"] = False
    app.config["SECURITY_TRACKABLE"] = False
    app.config["SECURITY_CONFIRMABLE"] = False
    app.config["SECURITY_TWO_FACTOR"] = False
    app.config["SECURITY_WEBAUTHN"] = False

    database_uri = build_database_uri()
    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    engine_options: dict = {"pool_pre_ping": True}
    if database_uri.startswith("postgresql"):
        engine_options["connect_args"] = {"connect_timeout": 5}
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options
    return database_uri


def init_security(app: Flask) -> Security:
    """Поднимает Flask-Security-Too с общей моделью User.

    Маршруты Flask-Security не регистрируются: /login и /register остаются
    в сервисе авторизации. Пароль здесь не хешируется. Сервис авторизации
    проверяет password_hash через werkzeug (scrypt) и только после этого
    вызывает flask_security.login_user.
    """
    configure_app(app)

    # Права не подгружаются связью roles: таблицы ролей нет.
    app.config["SECURITY_JOIN_USER_ROLES"] = False
    # Команды CLI users/roles рассчитаны на таблицу ролей и здесь не нужны.
    app.config["SECURITY_CLI_USERS_NAME"] = None
    app.config["SECURITY_CLI_ROLES_NAME"] = None

    db.init_app(app)
    datastore = SQLAlchemyUserDatastore(db, User, _RoleStub)
    security = Security(app, datastore, register_blueprint=False)
    # LoginManager запоминает обработчик в момент init_app, поэтому
    # подменяем оба: декоратор auth_required и @login_required.
    security.unauthn_handler(_guest_to_login)
    security.login_manager.unauthorized_callback = _guest_to_login
    return security
