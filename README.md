# 🐳 Микросервисная архитектура с Event-Driven подходом

Учебный проект, демонстрирующий построение отказоустойчивой микросервисной архитектуры с использованием API Gateway, изолированных сервисов и асинхронного брокера сообщений (NATS JetStream).

## 🚀 Быстрый старт

1. Убедитесь, что у вас установлен и запущен **Docker Desktop**.
2. В корне проекта (где лежит `docker-compose.yml`) выполните:
   ```bash
   docker compose up --build -d
   ```
3. Откройте браузер и перейдите по адресу: **http://localhost:8080**.
4. Чтобы увидеть работу событийной модели, откройте логи фронтенда:
   ```bash
   docker compose logs -f frontend-service
   ```

## 🧪 Тестирование

Юнит-тесты запускаются **в Docker-контейнерах** (по одному на сервис), изолированно от рабочего стека:

```bash
# Все наборы сразу (сборка образов и прогон)
docker compose -f docker-compose.test.yml up --build

# Каждый набор по отдельности (удобно для CI — свой код выхода)
docker compose -f docker-compose.test.yml run --rm shared-auth-tests
docker compose -f docker-compose.test.yml run --rm gateway-tests
docker compose -f docker-compose.test.yml run --rm auth-tests
docker compose -f docker-compose.test.yml run --rm user-profile-tests
docker compose -f docker-compose.test.yml run --rm frontend-tests
```

| Набор | Что проверяет | Тестов |
| :--- | :--- | :---: |
| `shared-auth-tests` | Согласование потока NATS: создание и дополнение subject'ов, обработка сбоя брокера | 4 |
| `auth-tests` | Модели, регистрация/вход/выход, вход по логину и email, запись `fs_uniquifier` в сессию | 23 |
| `user-profile-tests` | Кабинет, смена имени и пароля, **общая сессия и общий формат пароля с auth-backend** | 14 |
| `gateway-tests` | Маршрутизация (включая `/user/*`), проброс заголовков/куки/тела, перезапись `Location`, 502 | 12 |
| `frontend-tests` | Лендинг и обработчик `user.registered` | 3 |

Всего: **56 тестов**.

Тестовые БД и фоновые подключения к NATS изолированы от боевых (`DATABASE_URL`, `TESTING=1`).

## 📚 Документация

Вся подробная документация проекта находится в папке `docs/`:

*   [Архитектура проекта и UML-диаграммы](docs/architecture.md)
*   [Контракты (HTTP API и события NATS)](docs/contracts.md)
*   **Описание микросервисов:**
    *   [API Gateway](docs/services/gateway.md)
    *   [Auth Backend](docs/services/auth-service.md)
    *   [User Profile Service](docs/services/user-profile-service.md)
    *   [Frontend Service](docs/services/frontend-service.md)
    *   [Shared Auth Package](docs/services/shared-auth.md) — общий код сервисов идентичности

## 🛠 Технологический стек
*   **Язык:** Python 3.11
*   **Веб-фреймворк:** Flask 3.1.2 (сервисы идентичности), Flask 3.0.3 (gateway, frontend)
*   **ORM:** Flask-SQLAlchemy 3.1.1
*   **Аутентификация:** Flask-Security-Too 5.9.2
*   **Брокер сообщений:** NATS 2.14 (JetStream)
*   **Контейнеризация:** Docker, Docker Compose