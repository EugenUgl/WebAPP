import asyncio
import json
import logging
import os

import nats

logger = logging.getLogger(__name__)

# Адрес брокера и параметры подключения.
# Приоритет источников:
#   1. NATS_URL — явная переменная (Docker Compose, локальный запуск).
#   2. ConnectionStrings__nats — переменная, которую инжектит .NET Aspire
#      через WithReference(nats); содержит логин/пароль.
#   3. Значение по умолчанию для docker-compose.
NATS_URL = (
    os.environ.get("NATS_URL")
    or os.environ.get("ConnectionStrings__nats")
    or "nats://nats:4222"
)

STREAM_NAME = "USER_EVENTS"
SUBJECT = "user.registered"

# Жёсткие таймауты: публикация не должна блокировать HTTP-запрос пользователя.
CONNECT_TIMEOUT = 2.0
PUBLISH_TIMEOUT = 2.0


async def _publish_message(username: str):
    # allow_reconnect=False — при недоступном брокере сразу получаем ошибку,
    # а не бесконечный цикл переподключений.
    nc = await nats.connect(
        NATS_URL,
        allow_reconnect=False,
        connect_timeout=CONNECT_TIMEOUT,
    )
    try:
        js = nc.jetstream()

        # Создаем поток (Stream), если его еще нет.
        # Уже существующий поток считается нормой — ошибку не логируем как сбой.
        try:
            await js.add_stream(name=STREAM_NAME, subjects=[SUBJECT])
        except Exception:
            pass

        payload = {"username": username}
        ack = await js.publish(
            SUBJECT,
            json.dumps(payload).encode(),
            timeout=PUBLISH_TIMEOUT,
        )
        logger.info("Событие %s отправлено в NATS. Sequence: %s", SUBJECT, ack.seq)
    finally:
        await nc.close()


def publish_user_registered(username: str):
    """Синхронная обертка для вызова из Flask.

    Публикация вспомогательная: пользователь уже сохранён в БД, поэтому
    ошибка или таймаут брокера логируется, но не ломает HTTP-ответ.
    """
    try:
        asyncio.run(_publish_message(username))
    except Exception as e:
        logger.error("Ошибка при отправке события в NATS (%s): %s", NATS_URL, e)
