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
├── tests/                   # Тесты
│   ├── books/               # Разбор EPUB и маршруты books-service (SQLite в памяти)
│   ├── feed/                # Посты ленты без Elasticsearch
│   └── gateway/
│       ├── test_gateway.py
│       └── requirements-test.txt
├── postgres/
│   └── init/
│       └── 01-booksdb.sql   # CREATE DATABASE booksdb при пустом томе postgres_data
├── WebApp.AppHost/          # .NET Aspire AppHost (оркестратор для разработки)
│   ├── Program.cs           # Топология: 6 Python-сервисов + PostgreSQL + Elasticsearch + NATS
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
├── flask-auth-service/      # Микросервис авторизации
│   ├── app/
│   │   ├── __init__.py      # Инициализация Flask и подключения к PostgreSQL
│   │   ├── events.py        # Публикация событий в NATS
│   │   ├── models.py        # Реэкспорт User из shared-auth
│   │   └── routes.py        # Регистрация, вход и /internal
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── requirements.txt     # Flask + Flask-Security + psycopg + nats-py
│   └── run.py
├── user-profile-service/    # Личный кабинет
│   ├── app/
│   │   ├── __init__.py
│   │   └── routes.py        # /dashboard, /users, /logout
│   ├── Dockerfile
│   ├── requirements.txt
│   └── run.py
├── shared-auth/             # Общая модель и сессия Flask-Security
│   ├── pyproject.toml
│   └── shared_auth/
├── feed-service/            # Микросервис ленты (ElasticFeeds)
│   ├── app.py               # Страницы лент, /internal/following и /internal/posts
│   ├── feeds.py             # Обёртка над ElasticFeeds
│   ├── Dockerfile
│   ├── requirements.txt
│   └── run.py
└── books-service/           # Книги EPUB и страница читалки
    ├── app.py               # Страницы, загрузка, публикация в ленту
    ├── books.py             # Модель book и файл на диске
    ├── database.py          # Строка подключения booksdb
    ├── epub.py              # Разбор EPUB
    ├── static/              # epub.min.js 0.3.93 и jszip.min.js 3.7.1
    ├── Dockerfile
    ├── requirements.txt
    └── run.py
```

> **Примечание:** данные пользователей хранятся в PostgreSQL (база `usersdb`, том `postgres_data`). Эту базу читают и авторизация, и кабинет: сессия Flask-Security хранит `fs_uniquifier`, поэтому обоим процессам нужна одна модель и одна база. Книги — отдельная база `booksdb` на том же сервере, файлы EPUB — в томе `books_data` (в Aspire том `webapp-books-data`). Порт сервиса книг на хосте в Aspire — **5105**. Посты и подписки — в Elasticsearch (том `es_data`). Локальные файлы этих хранилищ в рабочем каталоге не создаются. Скрипт `postgres/init/01-booksdb.sql` выполняется только на пустом томе `postgres_data`. Уже заполненный том надо пересоздать или один раз выполнить `CREATE DATABASE booksdb`.

## 🐳 Сборка и запуск

### Вариант 1 — Docker Compose (полный контейнерный режим)

```bash
docker compose up --build -d
```

Приложение: **http://localhost:8080**

### Вариант 2 — .NET Aspire (локальная разработка)

Python-сервисы тоже запускаются в контейнерах: Aspire собирает их из `Dockerfile` вместе с контейнерами PostgreSQL, Elasticsearch и NATS. Отдельные процессы в `.venv` на хосте не создаются, Python на хосте не требуется.

```bash
dotnet run --project WebApp.AppHost
```

Приложение: **http://localhost:8080**, панель мониторинга: **http://localhost:15101**

Подробнее — [описание Aspire AppHost](services/aspire-apphost.md).

### Прогон тестов API Gateway

```bash
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

Все версии базовых образов и Python-зависимостей зафиксированы (`FROM python:3.11.9-slim`, `postgres:16.4-alpine`, `nats:2.14-alpine`, `elasticsearch:9.2.1`, `requirements.txt` с точными версиями) — это требование [CONTRIBUTING.md](../CONTRIBUTING.md) о воспроизводимости сборок. Контейнеры PostgreSQL, Elasticsearch и NATS оснащены проверками готовности (`healthcheck`): `auth-backend` стартует после PostgreSQL и NATS, `feed-service` — после Elasticsearch, `books-service` — после PostgreSQL, `frontend-service` ожидает готовности NATS. Шлюз зависит от сервиса книг. Страница пользователей ходит в ленту по `FEED_SERVICE_URL` без ожидания её старта: если лента ещё не поднялась, таблица открывается с кнопками «Подписаться».



## 🧩 Компонентная UML-диаграмма

Показывает логические блоки системы и направления их взаимодействия.

```mermaid
flowchart TD
    Client([Клиент / Браузер])
    
    subgraph System["Микросервисная система"]
        GW["API Gateway<br/>(порт 80)"]
        FE["Frontend Service<br/>(порт 5000)"]
        AU["Auth Backend<br/>(порт 5000)"]
        PR["User Profile<br/>(порт 5000)"]
        FD["Feed Service<br/>(порт 5000)"]
        BK["Books Service<br/>(порт 5000, хост Aspire 5105)"]
        NATS[("NATS JetStream<br/>(порт 4222)")]
        DB[("PostgreSQL: usersdb<br/>(порт 5432)")]
        BDB[("PostgreSQL: booksdb<br/>(порт 5432)")]
        ES[("Elasticsearch<br/>(порт 9200)")]
    end

    Client -->|"HTTP :8080"| GW
    GW -->|"Маршрут: /"| FE
    GW -->|"Маршрут: /feed"| FD
    GW -->|"Маршрут: /books"| BK
    GW -->|"/dashboard /users /logout"| PR
    GW -->|"/login /register"| AU
    GW -->|"/internal → 404"| GW
    
    AU -->|"Публикация: user.registered"| NATS
    NATS -->|"Подписка: user.registered"| FE
    PR -->|"GET /internal/following"| FD
    FD -->|"GET /internal/me и /internal/users"| AU
    BK -->|"GET /internal/me"| AU
    BK -->|"POST /internal/posts"| FD
    
    AU -->|"SQLAlchemy (psycopg)"| DB
    PR -->|"та же usersdb"| DB
    BK -->|"SQLAlchemy (psycopg)"| BDB
    FD -->|"Индексы feeds и network"| ES
    
    classDef client fill:#f9f,stroke:#333,stroke-width:2px;
    classDef service fill:#bbf,stroke:#333,stroke-width:2px;
    classDef broker fill:#fbb,stroke:#333,stroke-width:2px;
    classDef db fill:#bfb,stroke:#333,stroke-width:2px;
    
    class Client client;
    class GW,FE,AU,PR,FD,BK service;
    class NATS broker;
    class DB,BDB,ES db;
```

`usersdb` и `booksdb` — две базы одного PostgreSQL. Шлюз не проксирует `/internal/...`. Сервис ленты и сервис книг вызывают авторизацию по `AUTH_SERVICE_URL`. Кабинет вызывает ленту по `FEED_SERVICE_URL` (`GET /internal/following`), сервис книг — `POST /internal/posts`. Вызовы передают cookie сессии. Авторизация и кабинет подписывают её одним `SECRET_KEY`. Файлы EPUB лежат в томе `books_data`.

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
            PR_C["Контейнер: microservice-user-profile"]
            FD_C["Контейнер: microservice-feed"]
            BK_C["Контейнер: microservice-books"]
            PG_C["Контейнер: postgres (usersdb, booksdb)"]
            ES_C["Контейнер: elasticsearch"]
            NATS_C["Контейнер: microservice-nats"]
            
            Vol[("Том: postgres_data")]
            VolEs[("Том: es_data")]
            VolBooks[("Том: books_data")]
        end
    end
    
    Port8080 --> GW_C
    GW_C --> FE_C
    GW_C --> AU_C
    GW_C --> PR_C
    GW_C --> FD_C
    GW_C --> BK_C
    AU_C --> PG_C
    PR_C --> PG_C
    BK_C -->|"booksdb"| PG_C
    AU_C --> NATS_C
    PR_C -->|"FEED_SERVICE_URL"| FD_C
    BK_C -->|"POST /internal/posts"| FD_C
    BK_C -->|"AUTH_SERVICE_URL"| AU_C
    FD_C --> ES_C
    FD_C -->|"AUTH_SERVICE_URL"| AU_C
    FE_C --> NATS_C
    PG_C -.->|"Хранит данные"| Vol
    ES_C -.->|"Хранит посты и подписки"| VolEs
    BK_C -.->|"Файлы EPUB"| VolBooks
```