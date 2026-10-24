"""Общая работа с брокером NATS JetStream.

Все сервисы пишут события в один поток `USER_EVENTS`, поэтому объявление потока
должно быть согласованным: если каждый сервис создаст поток со своим списком
subject'ов, события остальных будут отклоняться с ошибкой
``nats: no response from stream``.
"""

import asyncio
import json
import logging

import nats

logger = logging.getLogger(__name__)

NATS_URL = "nats://nats:4222"

#: Имя общего потока событий пользователя.
STREAM_NAME = "USER_EVENTS"

#: Событие о регистрации пользователя (публикует auth-backend).
SUBJECT_USER_REGISTERED = "user.registered"

#: Событие об изменении профиля (публикует user-profile-service).
SUBJECT_PROFILE_UPDATED = "user.profile_updated"

#: Все subject'ы, которые должен принимать общий поток.
STREAM_SUBJECTS = [SUBJECT_USER_REGISTERED, SUBJECT_PROFILE_UPDATED]


async def ensure_stream(js):
    """Гарантировать, что поток существует и покрывает все subject'ы."""
    from nats.js import api

    try:
        info = await js.stream_info(STREAM_NAME)
    except Exception:
        info = None

    if info is None:
        await js.add_stream(name=STREAM_NAME, subjects=STREAM_SUBJECTS)
        return

    # Поток мог быть создан другим сервисом — тогда в нём нет части subject'ов.
    subjects = list(info.config.subjects or [])
    if any(subject not in subjects for subject in STREAM_SUBJECTS):
        await js.update_stream(
            api.StreamConfig(name=STREAM_NAME, subjects=sorted(set(subjects + STREAM_SUBJECTS)))
        )


async def publish_event(subject, payload):
    """Опубликовать событие в общий поток, создав или дополнив его."""
    nc = await nats.connect(NATS_URL)
    try:
        js = nc.jetstream()
        await ensure_stream(js)
        ack = await js.publish(subject, json.dumps(payload).encode())
        logger.info("Событие %s отправлено в NATS. Sequence: %s", subject, ack.seq)
        return ack
    finally:
        await nc.close()


def publish(subject, payload):
    """Синхронная обёртка для вызова из Flask.

    Ошибки брокера логируются и не прерывают пользовательский сценарий.
    """
    try:
        return asyncio.run(publish_event(subject, payload))
    except Exception as e:
        logger.error("Ошибка при отправке события в NATS: %s", e)
        return None
