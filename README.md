# 🐳 Микросервисная архитектура с Event-Driven подходом

Учебный проект, демонстрирующий построение отказоустойчивой микросервисной архитектуры с использованием API Gateway, изолированных сервисов и асинхронного брокера сообщений (NATS JetStream).

## 🚀 Быстрый старт

### Вариант 1 — Docker Compose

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

### Вариант 2 — .NET Aspire (для локальной разработки)

Требуется **.NET SDK 10.0+** и **Python 3.11+** на хосте.

1. Запустите AppHost:
   ```bash
   dotnet run --project WebApp.AppHost
   ```
2. Приложение: **http://localhost:8080**, панель мониторинга Aspire: **http://localhost:15101**.

Виртуальные окружения `.venv` и зависимости из `requirements.txt` создаются **автоматически** — вручную готовить окружение не нужно. Если `python` не найден в `PATH`, укажите его явно: `$env:PYTHON_EXE = 'C:\Python312\python.exe'`.

Подробнее — [docs/services/aspire-apphost.md](docs/services/aspire-apphost.md).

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
    *   [.NET Aspire AppHost (оркестратор)](docs/services/aspire-apphost.md)

## 🛠 Технологический стек
*   **Язык:** Python 3.11 (базовый образ `python:3.11.9-slim`)
*   **Веб-фреймворк:** Flask 3.0.3
*   **HTTP-клиент (шлюз):** requests 2.31.0
*   **ORM:** Flask-SQLAlchemy 3.1.1
*   **Аутентификация:** Flask-Login 0.6.3
*   **Брокер сообщений:** NATS 2.14 (JetStream), клиент `nats-py` 2.9.0
*   **Тесты:** pytest 8.2.0, pytest-mock 3.14.0
*   **Оркестрация (dev):** .NET Aspire 17.0.0 на .NET 10
*   **Контейнеризация:** Docker, Docker Compose

Все версии зависимостей зафиксированы в `requirements.txt` каждого сервиса, чтобы сборки были воспроизводимыми.

