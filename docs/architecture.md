# 🏗 Архитектура проекта

Этот документ описывает общую структуру проекта, логическое и физическое взаимодействие компонентов.

## 📁 Структура проекта

```text
WebAPP/
├── docker-compose.yml       # Оркестрация контейнеров
├── README.md                # Главная страница документации
├── docs/                    # Данная папка с документацией
├── gateway/                 # API Gateway (точка входа)
│   ├── Dockerfile
│   └── gateway.py
├── frontend-service/        # Микросервис UI
│   ├── Dockerfile
│   └── app.py
├── shared-auth/             # Общий код сервисов идентичности
│   └── shared_auth/
│       ├── config.py        # Единые настройки Flask-Security
│       ├── identity.py      # Инициализация и вход в сессию
│       └── models.py        # Общая модель User/Role
├── flask-auth-service/      # Микросервис авторизации
│   ├── app/
│   │   ├── __init__.py      # Инициализация Flask и БД
│   │   ├── events.py        # Публикация событий в NATS
│   │   ├── models.py        # Реэкспорт общей модели User
│   │   └── routes.py        # HTTP-маршруты (регистрация, вход, выход)
│   ├── Dockerfile
│   ├── requirements.txt
│   └── run.py
└── user-profile-service/    # Микросервис личного кабинета
    ├── app/
    │   ├── __init__.py      # Инициализация Flask и БД
    │   ├── events.py        # Публикация событий в NATS
    │   ├── models.py        # Реэкспорт общей модели User
    │   ├── routes.py        # HTTP-маршруты кабинета
    │   └── templates/       # Шаблоны кабинета и страниц Flask-Security
    ├── Dockerfile
    ├── requirements.txt
    └── run.py
```

## 🧩 Компонентная UML-диаграмма (Component Diagram)

Показывает логические блоки системы и направления их взаимодействия.

```mermaid
flowchart TD
    Client([Клиент / Браузер])
    
    subgraph System["Микросервисная система"]
        GW["API Gateway\n(Port 80)"]
        FE["Frontend Service\n(Port 5000)"]
        AU["Auth Backend\n(Port 5000)"]
        PR["User Profile Service\n(Port 5000)"]
        NATS[("NATS JetStream\n(Port 4222)")]
        DB[("Общая SQLite DB\nuserdb")]
    end

    Client -->|HTTP :8080| GW
    GW -->|Маршрут: /| FE
    GW -->|Маршрут: /login, /register| AU
    GW -->|Маршрут: /user/*| PR
    
    AU -->|Публикация: user.registered| NATS
    PR -->|Публикация: user.profile_updated| NATS
    NATS -->|Подписка: user.registered| FE
    
    AU -->|SQLAlchemy| DB
    PR -->|SQLAlchemy| DB
    
    classDef client fill:#f9f,stroke:#333,stroke-width:2px;
    classDef service fill:#bbf,stroke:#333,stroke-width:2px;
    classDef broker fill:#fbb,stroke:#333,stroke-width:2px;
    classDef db fill:#bfb,stroke:#333,stroke-width:2px;
    
    class Client client;
    class GW,FE,AU,PR service;
    class NATS broker;
    class DB db;
```

## 🔐 Общая сессия и общая база

`auth-backend` и `user-profile-service` делят одну БД и один пакет `shared-auth`.
Это не оптимизация, а требование: Flask-Security хранит в сессии идентификатор
`fs_uniquifier`, поэтому обе стороны обязаны использовать одинаковую модель
пользователя и одинаковые `SECRET_KEY` / `SECURITY_PASSWORD_SALT`.

```mermaid
sequenceDiagram
    actor User
    participant GW as API Gateway
    participant AU as Auth Backend
    participant PR as User Profile Service
    participant DB as Общая БД

    User->>GW: POST /login
    GW->>AU: POST /login
    AU->>DB: Поиск пользователя, проверка пароля
    AU->>AU: login_user → в сессию пишется fs_uniquifier
    AU-->>GW: 302 Redirect на /user/profile
    GW-->>User: 302 Redirect + Set-Cookie (session)

    User->>GW: GET /user/profile (та же cookie)
    GW->>PR: GET /user/profile
    PR->>DB: SELECT по fs_uniquifier из сессии
    DB-->>PR: Запись пользователя
    PR-->>GW: 200 OK (HTML кабинета)
    GW-->>User: 200 OK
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
            PR_C[Контейнер: microservice-user-profile]
            NATS_C[Контейнер: microservice-nats]
            
            Vol[(Volume: userdb)]
        end
    end
    
    Port8080 --> GW_C
    GW_C --> FE_C
    GW_C --> AU_C
    GW_C --> PR_C
    AU_C --> NATS_C
    PR_C --> NATS_C
    FE_C --> NATS_C
    AU_C -.->|Хранит данные| Vol
    PR_C -.->|Хранит данные| Vol
```