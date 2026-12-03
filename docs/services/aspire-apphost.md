# 🐳 .NET Aspire AppHost

## Описание

`WebApp.AppHost` — оркестратор развёртывания всей системы. Он описывает в одном C#-файле (`Program.cs`) все ресурсы: Python-сервисы (`flask-auth-service`, `feed-service`, `frontend-service`, `books-service`, `gateway`), сервер баз данных **PostgreSQL** (`postgres` с базами `usersdb` и `booksdb`), **Elasticsearch** для ленты и брокер **NATS JetStream**.

Все сервисы и инфраструктурные узлы запускаются в Docker-контейнерах, а `usersdb` и `booksdb` отображаются на панели мониторинга как самостоятельные ресурсы базы данных на сервере `postgres`. Образы Python-сервисов Aspire собирает из их `Dockerfile`, а PostgreSQL и NATS поднимаются готовыми официальными образами. Наряду с `docker-compose.yml` это способ локальной разработки: Aspire собирает образы, поднимает контейнеры в правильном порядке, передаёт строки подключения и внутренние адреса между сервисами и даёт единую панель мониторинга.

## Ответственности

*   Описание топологии системы в `WebApp.AppHost/Program.cs`.
*   Сборка и запуск Python-сервисов контейнерами (`AddDockerfile`).
*   Подъём контейнера PostgreSQL с постоянным томом данных (`AddPostgres` + `WithDataVolume`) и регистрация баз данных `usersdb` и `booksdb` (`AddDatabase`).
*   Подъём контейнера Elasticsearch 9.2.1 с постоянным томом (`AddContainer` + `WithVolume`). Пакета `Aspire.Hosting.Elasticsearch` версии 17.0.0 на NuGet нет, поэтому используется обычный контейнер официального образа.
*   Подъём контейнера NATS с включённым JetStream и постоянным томом данных.
*   Передача сервисам адресов и строк подключения через переменные окружения (`WithReference`, `GetEndpoint`). `GetEndpoint` для шлюза даёт внутренний адрес сети контейнеров.
*   Ожидание готовности ресурсов (`WaitFor`) перед запуском зависимых сервисов.
*   Панель мониторинга: состояние ресурсов, журналы в реальном времени, трассировки.

## Требования

| Компонент | Версия |
| :--- | :--- |
| .NET SDK | **10.0** или новее (проект на `net10.0`) |
| Docker Desktop | запущен (контейнеры сервисов, PostgreSQL, Elasticsearch и NATS) |

Python на хосте не требуется.

Пакеты NuGet (все **17.0.0**):

*   `Aspire.Hosting.AppHost`
*   `Aspire.Hosting.Dotnet`
*   `Aspire.Hosting.Nats`
*   `Aspire.Hosting.PostgreSQL`

## 🚀 Запуск

### Единственный шаг

```bash
dotnet run --project WebApp.AppHost
```

Зависимости Python ставятся при сборке образа из `Dockerfile`, отдельно готовить окружение на хосте не нужно.

Панель мониторинга: **http://localhost:15101** (профиль `http`) или **https://localhost:17101** (профиль `https`).

Приложение: **http://localhost:8080** — точка входа (API Gateway).

## 📋 Ресурсы и порты

| Ресурс | Тип | Порт хоста | Порт контейнера (`targetPort`) | Назначение |
| :--- | :--- | :--- | :--- | :--- |
| `gateway` | контейнер | **8080** | **80** | Внешняя точка входа |
| `flask-auth-service` | контейнер | 5101 | 5000 | Аутентификация, работа с БД `usersdb` |
| `frontend-service` | контейнер | 5102 | 5000 | Главная страница + подписчик JetStream |
| `feed-service` | контейнер | 5103 | 5000 | Ленты ElasticFeeds |
| `user-profile-service` | контейнер | 5104 | 5000 | Личный кабинет: `/dashboard`, `/users`, `/logout` |
| `books-service` | контейнер | **5105** | **5000** | Книги EPUB и страница читалки |
| `postgres` | контейнер | случайный | 5432 | Сервер СУБД PostgreSQL (постоянный том) |
| `elasticsearch` | контейнер | случайный | 9200 | Хранилище постов и подписок (постоянный том) |
| `usersdb` | база данных | — | — | Логическая БД пользователей на сервере `postgres` |
| `booksdb` | база данных | — | — | Логическая БД книг на сервере `postgres` |
| `nats` | контейнер | случайный | 4222 | Брокер с JetStream (постоянный том) |

`targetPort` совпадает с `EXPOSE` в Dockerfile и с портом по умолчанию в коде сервиса. Переменная `PORT` в контейнер не передаётся.

Данные `postgres`, `nats` и `elasticsearch` сохраняются между перезапусками в именованных томах Docker. Файлы EPUB сервиса книг лежат в томе `webapp-books-data`, смонтированном в `/data/books`.

> ⚠️ Порты хоста 5001/5002 намеренно не используются — в этой системе их часто занимают другие контейнеры. Внутри контейнера сервисы слушают 5000 и 80.

## UML: Диаграмма развертывания

```mermaid
flowchart TB
    subgraph Host["Хост-машина"]
        Dev[/"dotnet run --project WebApp.AppHost"/]
        Dash["Панель Aspire<br/>:15101"]

        subgraph Docker["Docker"]
            GW["gateway<br/>:8080 → :80"]
            AU["flask-auth-service<br/>:5101 → :5000"]
            FE["frontend-service<br/>:5102 → :5000"]
            FD["feed-service<br/>:5103 → :5000"]
            BK["books-service<br/>:5105 → :5000"]
            PG["postgres<br/>:5432"]
            UDB[("usersdb")]
            BDB[("booksdb")]
            ES["elasticsearch<br/>:9200"]
            NATS_C["nats<br/>JetStream :4222"]
            VolPg[("том данных postgres")]
            VolEs[("том данных elasticsearch")]
            VolNats[("том данных nats")]
            VolBooks[("том webapp-books-data")]
        end
    end

    Dev --> Dash
    Dev --> Docker
    Browse([Браузер]) -->|":8080"| GW
    GW -->|"сеть контейнеров"| AU
    GW -->|"сеть контейнеров"| FE
    GW -->|"сеть контейнеров"| FD
    GW -->|"сеть контейнеров"| BK
    AU -->|"ConnectionStrings__usersdb"| UDB
    AU -->|"FEED_SERVICE_URL"| FD
    BK -->|"ConnectionStrings__booksdb"| BDB
    BK -->|"AUTH_SERVICE_URL"| AU
    BK -->|"POST /internal/posts"| FD
    FD -->|"ES_HOST, ES_PASS"| ES
    PG --- UDB
    PG --- BDB
    PG --- VolPg
    ES --- VolEs
    BK --- VolBooks
    AU -->|"ConnectionStrings__nats"| NATS_C
    FE -->|"ConnectionStrings__nats"| NATS_C
    NATS_C --- VolNats
```

## UML: Диаграмма последовательности (запуск)

```mermaid
sequenceDiagram
    participant Dev as Разработчик
    participant AH as AppHost
    participant DC as Docker

    Dev->>AH: dotnet run --project WebApp.AppHost
    AH->>DC: Запуск postgres, elasticsearch и nats (WithJetStream)
    DC-->>AH: инфраструктура готова
    AH->>DC: Сборка flask-auth-service (WaitFor usersdb, nats)
    AH->>DC: Сборка frontend-service (WaitFor nats)
    AH->>DC: Сборка feed-service (WaitFor elasticsearch, auth)
    Note over AH,DC: FEED_SERVICE_URL у auth — адрес ленты, взаимного WaitFor нет
    AH->>DC: Сборка books-service (хост 5105 → 5000, WaitFor booksdb и auth)
    Note over AH,DC: том webapp-books-data смонтирован в /data/books, переменная PORT не задаётся
    AH->>DC: Сборка gateway (хост 8080 → 80)
    Note over AH,DC: AUTH, FRONTEND, FEED и BOOKS URL — внутренние адреса сети контейнеров
    DC-->>AH: gateway запущен (WaitFor auth, frontend, feed, кабинет и books)
    AH-->>Dev: Панель http://localhost:15101
```

## 🔑 Передача переменных окружения

Ключевая часть конфигурации — переменные, которые Aspire передаёт сервисам:

| Сервис | Переменная | Источник |
| :--- | :--- | :--- |
| `gateway` | `AUTH_SERVICE_URL` | `GetEndpoint("http")` у `flask-auth-service` |
| `gateway` | `FRONTEND_SERVICE_URL` | `GetEndpoint("http")` у `frontend-service` |
| `gateway` | `FEED_SERVICE_URL` | `GetEndpoint("http")` у `feed-service` |
| `gateway` | `BOOKS_SERVICE_URL` | `GetEndpoint("http")` у `books-service` |
| `feed-service` | `AUTH_SERVICE_URL` | `GetEndpoint("http")` у `flask-auth-service` |
| `feed-service` | `ES_HOST`, `ES_USER`, `ES_PASS` | конечная точка и пароль контейнера `elasticsearch` |
| `flask-auth-service` | `ConnectionStrings__usersdb` | `WithReference(usersDb)` |
| `flask-auth-service` | `ConnectionStrings__nats` | `WithReference(nats)` |
| `flask-auth-service` | `SECRET_KEY`, `SECURITY_PASSWORD_SALT` | те же значения, что у кабинета. Ими подписывается cookie сессии |
| `user-profile-service` | `ConnectionStrings__usersdb` | `WithReference(usersDb)`. Сервис стартует после авторизации (`WaitFor`) и схему не мигрирует |
| `user-profile-service` | `FEED_SERVICE_URL` | `GetEndpoint("http")` у `feed-service`. Нужен странице `/users`, чтобы отличить «Подписаться» от «Отписаться» |
| `user-profile-service` | `SECRET_KEY`, `SECURITY_PASSWORD_SALT` | те же значения, что у авторизации |
| `gateway` | `PROFILE_SERVICE_URL` | `GetEndpoint("http")` у `user-profile-service` |
| `books-service` | `ConnectionStrings__booksdb` | `WithReference(booksDb)`. Сервис стартует после базы и авторизации (`WaitFor`) |
| `books-service` | `AUTH_SERVICE_URL` | `GetEndpoint("http")` у `flask-auth-service` |
| `books-service` | `FEED_SERVICE_URL` | `GetEndpoint("http")` у `feed-service`. Им сервис публикует пост: `POST /internal/posts` |
| `books-service` | `BOOKS_DIR` | `/data/books`, том `webapp-books-data` |
| `frontend-service` | `ConnectionStrings__nats` | `WithReference(nats)` |

`GetEndpoint("http")` для шлюза даёт **внутренний адрес сети контейнеров** (`http://flask-auth-service:5000`, `http://frontend-service:5000`), а не `localhost` и не порт хоста. Снаружи приложение открывается как **http://localhost:8080**.

Переменная `PORT` в контейнер **не передаётся**. Процесс слушает порт по умолчанию из кода — тот же, что `EXPOSE` и `targetPort`.

Python-сервисы читают адреса при запуске (`os.environ`), поэтому один и тот же код работает и в Docker Compose, и в Aspire.

## ⚠️ Важные технические решения

### 1. `AddDockerfile`: сервисы — контейнеры

Python-сервисы (`flask-auth-service`, `frontend-service`, `feed-service`, `books-service`, `gateway`) регистрируются через `AddDockerfile`. Контекст сборки — каталог сервиса:

```csharp
builder.AddDockerfile("flask-auth-service", "../flask-auth-service")
    .WithHttpEndpoint(port: 5101, targetPort: 5000)
    .WithReference(usersDb)
    .WithReference(nats)
    .WaitFor(usersDb)
    .WaitFor(nats);
```

Так же устроены `frontend-service` (хост `5102`, `targetPort: 5000`), `feed-service` (хост `5103`, `targetPort: 5000`), `books-service` (хост `5105`, `targetPort: 5000`, том `webapp-books-data` в `/data/books`) и `gateway` (хост `8080`, `targetPort: 80`).

`targetPort` совпадает с портом по умолчанию в коде и с `EXPOSE` в Dockerfile. Переменную `PORT` не передают: иначе процесс внутри контейнера может начать слушать порт хоста.

`GetEndpoint("http")` Aspire разрешает во внутренний адрес (`http://flask-auth-service:5000`), и шлюз ходит по нему. Снаружи остаётся `http://localhost:8080`.

### 2. Чтение `ConnectionStrings__usersdb` (PostgreSQL)

Вызов `WithReference(usersDb)` передаёт в `flask-auth-service` строку подключения формата ADO.NET (`Host=...;Port=...;Username=...;Password=...;Database=...`) в переменной `ConnectionStrings__usersdb`. В `flask-auth-service/app/__init__.py` соблюдается следующий порядок источников для `SQLALCHEMY_DATABASE_URI`:

1.  `DATABASE_URL` — готовый URI `postgresql+psycopg://...` (используется в Docker Compose);
2.  `ConnectionStrings__usersdb` — разбирается по парам `ключ=значение` (пароль экранируется через `urllib.parse.quote_plus`) и преобразуется в URI `postgresql+psycopg://{user}:{password}@{host}:{port}/{database}`;
3.  значение по умолчанию для окружения Docker Compose.

Сервис книг читает свою базу в том же порядке в `books-service/database.py`: `DATABASE_URL`, затем `ConnectionStrings__booksdb` от `WithReference(booksDb)`. Пакет `shared-auth` он не подключает.

### 3. Чтение `ConnectionStrings__nats` (NATS JetStream)

Aspire передаёт строку подключения к NATS (с логином и паролем) в переменную `ConnectionStrings__nats`. В `app/events.py` и `frontend-service/app.py` реализован приоритет источников:

```python
NATS_URL = (
    os.environ.get("NATS_URL")              # Docker Compose
    or os.environ.get("ConnectionStrings__nats")   # Aspire
    or "nats://nats:4222"                          # значение по умолчанию
)
```

### 4. Таймауты и ожидание готовности

`AddNats` создаёт брокер **с аутентификацией**. Без учётных данных клиент получает `Authorization Violation`, а при недоступном хосте — уходит в бесконечный цикл переподключений. Поэтому в коде заданы:

*   `allow_reconnect=False`, `connect_timeout=2.0` при подключении;
*   `timeout=2.0` при публикации.

Без этих таймаутов `POST /register` зависал навсегда. Для PostgreSQL используется `WaitFor(usersDb)` на уровне оркестратора, `pool_pre_ping: True` в настройках пула соединений SQLAlchemy и короткий цикл повторных попыток при `db.create_all()` на случай инициализации СУБД при старте контейнера.

## 🛠 Технологический стек и стиль кода

*   **Язык:** C# (top-level statements)
*   **Платформа:** .NET 10 (`net10.0`)
*   **Стиль:** `PascalCase` для типов и методов, `camelCase` для локальных переменных, комментарии на русском
*   **Принцип:** `Program.cs` — единственное место описания топологии; сервисы не знают, кто их запускает

## 🔄 Связь с Docker Compose

Оба варианта запуска поддерживаются параллельно:

| Сценарий | Команда |
| :--- | :--- |
| Aspire (разработка) | `dotnet run --project WebApp.AppHost` |
| Docker Compose | `docker compose up --build -d` |

Код сервисов общий: адреса берутся из переменных окружения, значения по умолчанию рассчитаны на Docker Compose.
