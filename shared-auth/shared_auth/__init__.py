"""Общий код сервисов идентичности (auth-backend и user-profile-service).

Пакет вынесен отдельно, потому что оба сервиса обязаны использовать одну и ту же
модель пользователя: Flask-Security кладёт в сессию `fs_uniquifier`, и только
совпадающая модель гарантирует, что сессия, выданная при входе, будет принята
личным кабинетом.
"""

from .config import IDENTITY_CONFIG, apply_identity_config
from .identity import (
    create_user,
    get_current_user,
    get_datastore,
    init_identity,
    login_and_commit,
)
from .models import define_models

__all__ = [
    "IDENTITY_CONFIG",
    "apply_identity_config",
    "create_user",
    "define_models",
    "get_current_user",
    "get_datastore",
    "init_identity",
    "login_and_commit",
]
