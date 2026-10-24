"""Публикация событий auth-бэкенда в NATS JetStream."""

import logging

from shared_auth.events import SUBJECT_USER_REGISTERED, publish

logger = logging.getLogger(__name__)

SUBJECT = SUBJECT_USER_REGISTERED


def publish_user_registered(username: str):
    """Сообщить о регистрации нового пользователя.

    Синхронная обёртка для вызова из Flask: ошибки брокера логируются внутри
    `publish` и не прерывают регистрацию.
    """
    publish(SUBJECT, {"username": username})
