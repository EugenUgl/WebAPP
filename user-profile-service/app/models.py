"""Модель пользователя сервиса личного кабинета.

Модель берётся из общего пакета `shared_auth`: сервис должен читать ту же
таблицу `user`, что и auth-backend, и понимать тот же `fs_uniquifier` в сессии.
"""

from shared_auth import define_models

from . import db

User, Role = define_models(db)

__all__ = ["User", "Role"]
