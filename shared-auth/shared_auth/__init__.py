"""Общая модель пользователя и инициализация Flask-Security.

Пакет импортируют сервис авторизации и сервис личного кабинета.
Схему базы создаёт и мигрирует только авторизация.
"""

from .database import DEFAULT_DATABASE_URL, build_database_uri
from .models import User, db
from .security import (
    DEFAULT_PASSWORD_SALT,
    DEFAULT_SECRET_KEY,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_PATH,
    configure_app,
    init_security,
)

__all__ = [
    "DEFAULT_DATABASE_URL",
    "DEFAULT_PASSWORD_SALT",
    "DEFAULT_SECRET_KEY",
    "SESSION_COOKIE_NAME",
    "SESSION_COOKIE_PATH",
    "User",
    "build_database_uri",
    "configure_app",
    "db",
    "init_security",
]
