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
│   ├── Program.cs           # Топология: 3 Python-сервиса + NATS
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
    │   ├── __init__.py      # Инициализация Flask и БД
    │   ├── events.py        # Публикация событий в NATS
    │   ├── models.py        # Модель User
    │   └── routes.py        # HTTP-маршруты
    ├── Dockerfile
    ├── .dockerignore
    ├── instance/            # Том с SQLite-БД (в git не хранится)
    ├── requirements.txt
    └── run.py
```

> **Примечание:** база данных SQLite (`flask-auth-service/instance/`) в git не хранится — она создаётся автоматически при старте контейнера и сохраняется в примонтированном томе.

## 🐳 Сборка и запуск

### Вариант 1 — Docker Compose (полный контейнерный режим)

```bash
docker compose up --build -d
```

Приложение: **http://localhost:8080**

### Вариант 2 — .NET Aspire (локальная разработка)

Запускает Python-сервисы прямо на хосте в их `.venv`, а NATS — в контейнере.

```bash
python -m venv flask-auth-service/.venv
python -m venv frontend-service/.venv
python -m venv gateway/.venv

dotnet run --project WebApp.AppHost
```

Приложение: **http://localhost:8080**, панель мониторинга: **http://localhost:15001**

Подробнее — [описание Aspire AppHost](services/aspire-apphost.md).

### Прогон тестов API Gateway

```bash
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

Все версии базовых образов и Python-зависимостей зафиксированы (`FROM python:3.11.9-slim`, `requirements.txt` с точными версиями) — это требование [CONTRIBUTING.md](../CONTRIBUTING.md) о воспроизводимости сборок. NATS имеет `healthcheck`, а `auth-backend` и `frontend-service` стартуют только после того, как брокер станет здоровым (`depends_on: condition: service_healthy`).



## 🧩 Компонентная UML-диаграмма (Component Diagram)

Показывает логические блоки системы и направления их взаимодействия.

```mermaid
flowchart TD
    Client([Клиент / Браузер])
    
    subgraph System["Микросервисная система"]
        GW["API Gateway\n(Port 80)"]
        FE["Frontend Service\n(Port 5000)"]
        AU["Auth Backend\n(Port 5000)"]
        NATS[("NATS JetStream\n(Port 4222)")]
        DB[("SQLite DB")]
    end

    Client -->|HTTP :8080| GW
    GW -->|Маршрут: /| FE
    GW -->|Маршрут: /login, /register| AU
    
    AU -->|Публикация: user.registered| NATS
    NATS -->|Подписка: user.registered| FE
    
    AU -->|SQLAlchemy| DB
    
    classDef client fill:#f9f,stroke:#333,stroke-width:2px;
    classDef service fill:#bbf,stroke:#333,stroke-width:2px;
    classDef broker fill:#fbb,stroke:#333,stroke-width:2px;
    classDef db fill:#bfb,stroke:#333,stroke-width:2px;
    
    class Client client;
    class GW,FE,AU service;
    class NATS broker;
    class DB db;
```

## 🐳 Диаграмма развертывания (Deployment UML)

Отражает физическое размещение контейнеров в Docker-сети и проброс портов.

```mermaid
flowchart TB
    subgraph Host["Хост-машина (Windows/Mac/Linux)"]
        Port8080((Порт 8080))
        
        subgraph Docker["Docker Compose: microservice_network"]
            GW_C[Контейнер: microservice-gateway]
            FE_C[Контейнер: microservice-frontend]
            AU_C[Контейнер: microservice-auth-backend]
            NATS_C[Контейнер: microservice-nats]
            
            Vol[(Volume: ./instance)]
        end
    end
    
    Port8080 --> GW_C
    GW_C --> FE_C
    GW_C --> AU_C
    AU_C --> NATS_C
    FE_C --> NATS_C
    AU_C -.->|Хранит данные| Vol
```