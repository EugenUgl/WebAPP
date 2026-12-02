# 🏗 Архитектура проекта

Этот документ описывает общую структуру проекта, логическое и физическое взаимодействие компонентов.

## 📁 Структура проекта

```text
WebAPP/
├── docker-compose.yml       # Оркестрация контейнеров (основное окружение)
├── docker-compose.test.yml  # Отдельное окружение для запуска тестов gateway
├── .dockerignore            # Исключения для контекста сборки (корень проекта)
├── .gitignore               # Что не хранится в git (БД, кеши, секреты)
├── README.md                # Главная страница документации
├── CONTRIBUTING.md          # Правила разработки
├── docs/                    # Данная папка с документацией
├── tests/                   # Тесты (tests/gateway — для API Gateway)
│   └── gateway/
│       ├── test_gateway.py
│       └── requirements-test.txt
├── WebApp.AppHost/          # .NET Aspire AppHost (оркестратор для разработки)
│   ├── Program.cs           # Топология: 3 Python-сервиса + PostgreSQL + NATS
│   ├── WebApp.AppHost.csproj
│   ├── GlobalUsings.cs
│   └── Properties/launchSettings.json
├── gateway/                 # API Gateway (точка входа)
│   ├── Dockerfile           # Образ для запуска шлюза
│   ├── Dockerfile.test      # Образ для прогона тестов шлюза
│   ├── .dockerignore
│   ├── __init__.py          # Делает gateway пакетом (для импорта в тестах)
│   ├── requirements.txt     # Flask + requests (версии зафиксированы)
│   ├── requirements-test.txt
│   └── gateway.py
├── frontend-service/        # Микросервис UI
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt     # Flask + nats-py (версии зафиксированы)
│   └── app.py
└── flask-auth-service/      # Микросервис авторизации
    ├── app/
    │   ├── __init__.py      # Инициализация Flask и подключения к PostgreSQL
    │   ├── events.py        # Публикация событий в NATS
    │   ├── models.py        # Модель User
    │   └── routes.py        # HTTP-маршруты
    ├── Dockerfile
    ├── .dockerignore
    ├── requirements.txt     # Flask + SQLAlchemy + psycopg + nats-py
    └── run.py
```

> **Примечание:** данные пользователей хранятся в отдельном контейнере PostgreSQL (база `usersdb`) с постоянным томом Docker (`postgres_data` в Docker Compose и именованный том данных в .NET Aspire), поэтому локальные файлы базы данных в рабочем каталоге не создаются.

## 🐳 Сборка и запуск

### Вариант 1 — Docker Compose (полный контейнерный режим)

```bash
docker compose up --build -d
```

Приложение: **http://localhost:8080**

### Вариант 2 — .NET Aspire (локальная разработка)

Python-сервисы тоже запускаются в контейнерах: Aspire собирает их из `Dockerfile` вместе с контейнерами PostgreSQL и NATS. Отдельные процессы в `.venv` на хосте не создаются, Python на хосте не требуется.

```bash
dotnet run --project WebApp.AppHost
```

Приложение: **http://localhost:8080**, панель мониторинга: **http://localhost:15101**

Подробнее — [описание Aspire AppHost](services/aspire-apphost.md).

### Прогон тестов API Gateway

```bash
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

Все версии базовых образов и Python-зависимостей зафиксированы (`FROM python:3.11.9-slim`, `postgres:16.4-alpine`, `nats:2.14-alpine`, `requirements.txt` с точными версиями) — это требование [CONTRIBUTING.md](../CONTRIBUTING.md) о воспроизводимости сборок. Контейнеры PostgreSQL и NATS оснащены проверками готовности (`healthcheck`): `auth-backend` стартует только после перехода обоих инфраструктурных узлов в здоровое состояние (`depends_on: condition: service_healthy`), а `frontend-service` ожидает готовности NATS.



## 🧩 Компонентная UML-диаграмма

Показывает логические блоки системы и направления их взаимодействия.

```mermaid
flowchart TD
    Client([Клиент / Браузер])
    
    subgraph System["Микросервисная система"]
        GW["API Gateway<br/>(порт 80)"]
        FE["Frontend Service<br/>(порт 5000)"]
        AU["Auth Backend<br/>(порт 5000)"]
        NATS[("NATS JetStream<br/>(порт 4222)")]
        DB[("PostgreSQL: usersdb<br/>(порт 5432)")]
    end

    Client -->|"HTTP :8080"| GW
    GW -->|"Маршрут: /"| FE
    GW -->|"Маршрут: /login, /register"| AU
    
    AU -->|"Публикация: user.registered"| NATS
    NATS -->|"Подписка: user.registered"| FE
    
    AU -->|"SQLAlchemy (psycopg)"| DB
    
    classDef client fill:#f9f,stroke:#333,stroke-width:2px;
    classDef service fill:#bbf,stroke:#333,stroke-width:2px;
    classDef broker fill:#fbb,stroke:#333,stroke-width:2px;
    classDef db fill:#bfb,stroke:#333,stroke-width:2px;
    
    class Client client;
    class GW,FE,AU service;
    class NATS broker;
    class DB db;
```

## 🐳 Диаграмма развертывания

Отражает физическое размещение контейнеров в сети Docker и проброс портов.

```mermaid
flowchart TB
    subgraph Host["Хост-машина (Windows/macOS/Linux)"]
        Port8080(("Порт 8080"))
        
        subgraph Docker["Docker Compose: microservice_network"]
            GW_C["Контейнер: microservice-gateway"]
            FE_C["Контейнер: microservice-frontend"]
            AU_C["Контейнер: microservice-auth-backend"]
            PG_C["Контейнер: postgres (usersdb)"]
            NATS_C["Контейнер: microservice-nats"]
            
            Vol[("Том: postgres_data")]
        end
    end
    
    Port8080 --> GW_C
    GW_C --> FE_C
    GW_C --> AU_C
    AU_C --> PG_C
    AU_C --> NATS_C
    FE_C --> NATS_C
    PG_C -.->|"Хранит данные"| Vol
```