"""Модель пользователя auth-бэкенда.

Модель берётся из общего пакета `shared_auth`, чтобы совпадали и схема таблицы,
и формат хеша пароля, и значение `fs_uniquifier`, попадающее в сессию.
"""

from shared_auth import define_models

from . import db

User, Role = define_models(db)

__all__ = ["User", "Role"]
