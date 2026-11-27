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

## 🧪 Тесты

Тесты API Gateway запускаются в отдельном контейнере:

```bash
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

## 🗄 Данные

SQLite-база создаётся автоматически при первом старте `auth-backend` и сохраняется в `flask-auth-service/instance/` (примонтированный том). В git база не попадает — см. `.gitignore`.

## 📚 Документация

Вся подробная документация проекта находится в папке `docs/`:

*   [Архитектура проекта и UML-диаграммы](docs/architecture.md)
*   [Контракты (HTTP API и события NATS)](docs/contracts.md)
*   **Описание микросервисов:**
    *   [API Gateway](docs/services/gateway.md)
    *   [Auth Backend](docs/services/auth-service.md)
    *   [Frontend Service](docs/services/frontend-service.md)

## 🛠 Технологический стек
*   **Язык:** Python 3.11 (базовый образ `python:3.11.9-slim`)
*   **Веб-фреймворк:** Flask 3.0.3
*   **HTTP-клиент (шлюз):** requests 2.31.0
*   **ORM:** Flask-SQLAlchemy 3.1.1
*   **Аутентификация:** Flask-Login 0.6.3
*   **Брокер сообщений:** NATS 2.14 (JetStream), клиент `nats-py` 2.9.0
*   **Тесты:** pytest 8.2.0, pytest-mock 3.14.0
*   **Контейнеризация:** Docker, Docker Compose

Все версии зависимостей зафиксированы в `requirements.txt` каждого сервиса, чтобы сборки были воспроизводимыми.
