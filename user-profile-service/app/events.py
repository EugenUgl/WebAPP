"""Публикация событий сервиса личного кабинета в NATS JetStream."""

import logging

from shared_auth.events import SUBJECT_PROFILE_UPDATED, publish

logger = logging.getLogger(__name__)

SUBJECT = SUBJECT_PROFILE_UPDATED


def publish_profile_updated(username: str, display_name: str):
    """Сообщить об изменении профиля пользователя.

    Синхронная обёртка для вызова из Flask: ошибки брокера логируются внутри
    `publish` и не прерывают пользовательский сценарий.
    """
    publish(SUBJECT, {"username": username, "display_name": display_name})
