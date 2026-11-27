from flask import Flask, render_template_string
import asyncio
import nats
import json
import threading
import logging
import os
import time

# Адрес брокера. Приоритет источников:
#   NATS_URL — явная переменная (Docker Compose, локальный запуск);
#   ConnectionStrings__nats — строка подключения, которую инжектит .NET Aspire
#   через WithReference(nats) и которая содержит логин и пароль.
NATS_URL = (
    os.environ.get("NATS_URL")
    or os.environ.get("ConnectionStrings__nats")
    or "nats://nats:4222"
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Frontend] %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

HTML_INDEX = """
<!DOCTYPE html>
<html>
<head>
    <title>Главная страница микросервисов</title>
    <style>
        body { font-family: Arial, sans-serif; text-align: center; margin-top: 100px; background-color: #f4f4f9; }
        .container { background: white; padding: 40px; border-radius: 10px; box-shadow: 0 4px 8px rgba(0,0,0,0.1); display: inline-block; }
        .btn { display: inline-block; padding: 10px 20px; margin: 10px; text-decoration: none; color: white; background: #007bff; border-radius: 5px; }
        .btn:hover { background: #0056b3; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Добро пожаловать в Microservices App!</h1>
        <p>Этот лендинг отдается отдельным микросервисом (Frontend).</p>
        <p>Авторизация обрабатывается другим микросервисом (Auth Backend) через API Gateway.</p>
        <a href="/login" class="btn">Войти</a>
        <a href="/register" class="btn">Зарегистрироваться</a>
    </div>
</body>
</html>
"""

# --- Логика слушателя NATS JetStream ---

STREAM_NAME = "USER_EVENTS"
SUBJECT = "user.registered"
DURABLE_NAME = "frontend_consumer"

# Подключение к NATS не блокирует старт Flask: слушатель переподключается
# в фоне с нарастающей паузой, пока брокер или стрим не станут доступны.
RECONNECT_DELAY_MIN = 1.0
RECONNECT_DELAY_MAX = 30.0


async def message_handler(msg):
    try:
        data = json.loads(msg.data.decode())
        logger.info("Получено событие %s: новый пользователь %s", msg.subject, data.get("username"))
    except Exception as e:
        logger.error("Не удалось разобрать сообщение из NATS: %s", e)
    # Подтверждаем обработку даже при ошибке разбора, иначе сообщение
    # будет бесконечно переотправляться (poison message).
    await msg.ack()


async def ensure_stream(js) -> None:
    """Создаёт стрим USER_EVENTS, если его ещё нет.

    Раньше стрим создавал только auth-backend при публикации события. Если
    frontend-service стартовал первым, `pull_subscribe` падал с ошибкой
    «stream not found», поток слушателя умирал, и все события терялись.
    Теперь подписчик сам гарантирует наличие стрима — сервисы не зависят
    от порядка запуска.
    """
    try:
        await js.stream_info(STREAM_NAME)
    except Exception:
        try:
            await js.add_stream(name=STREAM_NAME, subjects=[SUBJECT])
            logger.info("Стрим %s создан подписчиком", STREAM_NAME)
        except Exception as e:
            # Наиболее вероятная причина — стрим успел создать другой сервис.
            logger.debug("Стрим %s уже существует или создаётся: %s", STREAM_NAME, e)


async def subscribe_loop() -> None:
    """Бесконечный цикл: подключение, подписка и получение сообщений."""
    delay = RECONNECT_DELAY_MIN

    while True:
        nc = None
        try:
            nc = await nats.connect(NATS_URL, connect_timeout=2.0)
            js = nc.jetstream()

            await ensure_stream(js)

            # Durable-консьюмер: запоминает, на каком сообщении остановились,
            # поэтому события не теряются при перезапуске контейнера.
            sub = await js.pull_subscribe(
                subject=SUBJECT,
                durable=DURABLE_NAME,
                stream=STREAM_NAME,
            )
            logger.info("Подключились к NATS, слушаем %s (durable=%s)", SUBJECT, DURABLE_NAME)
            delay = RECONNECT_DELAY_MIN  # успешная подписка — сбрасываем паузу

            while True:
                try:
                    msgs = await sub.fetch(batch=1, timeout=1)
                    for msg in msgs:
                        await message_handler(msg)
                except TimeoutError:
                    # Сообщений нет — нормальная ситуация, просто идём дальше.
                    # nats-py поднимает встроенный TimeoutError (asyncio.TimeoutError
                    # является его псевдонимом в Python 3.11+, поэтому ловим оба).
                    continue
                except Exception as e:
                    # Ошибка на уровне подписки (например, удалён консьюмер или
                    # потеряно соединение). Пробрасываем наверх, чтобы
                    # пересоздать подключение и подписку.
                    raise RuntimeError(f"Ошибка получения сообщений: {e}") from e

        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(
                "Слушатель NATS недоступен (%s). Повтор через %.0f с", e, delay
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2, RECONNECT_DELAY_MAX)
        finally:
            if nc is not None:
                try:
                    await nc.close()
                except Exception:
                    pass


def run_nats_listener():
    """Запуск слушателя в отдельном потоке (не блокирует Flask)."""
    while True:
        try:
            asyncio.run(subscribe_loop())
        except asyncio.CancelledError:
            break
        except Exception as e:
            # Сюда попадаем только при критической ошибке самого цикла.
            logger.error("Слушатель NATS остановлен: %s. Перезапуск...", e)
            time.sleep(2)


# Стартуем фоновый поток ДО запуска Flask
threading.Thread(target=run_nats_listener, daemon=True).start()

# --- Маршруты Flask ---

@app.route('/')
def index():
    return render_template_string(HTML_INDEX)

if __name__ == '__main__':
    # В Docker Compose — 5000, в .NET Aspire AppHost передаёт порт через переменную PORT.
    port = int(os.environ.get("PORT", "5000"))
    app.run(host='0.0.0.0', port=port)