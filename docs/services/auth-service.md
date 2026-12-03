# 🔐 Auth Backend Service

## Описание
Микросервис, отвечающий за управление пользователями, безопасность и аутентификацию. Изолирован от внешнего мира (доступен только через шлюз и внутри сети контейнеров). Хранит учётные записи в выделенной базе данных PostgreSQL (`usersdb`).

## Ответственности
*   Регистрация новых пользователей (хеширование паролей через `werkzeug.security`, поле `password_hash` длиной до 255 символов для хешей `scrypt`).
*   Аутентификация (проверка паролей, создание сессий).
*   Хранение данных в PostgreSQL (база `usersdb`, через `Flask-SQLAlchemy` и драйвер `psycopg`).
*   Формирование URI базы данных из переменных окружения (`DATABASE_URL` в Docker Compose или разбор строки `ConnectionStrings__usersdb` формата ADO.NET в .NET Aspire), проверка соединения (`pool_pre_ping`) и повторные попытки инициализации схемы при старте контейнера.
*   Публикация события `user.registered` в брокер NATS JetStream после успешной регистрации.
*   Управление ролями: флаги `is_owner` (владелец) и `is_admin` (администратор) у `User`. Просмотр `GET /users` защищён декоратором `login_required` и открыт любому вошедшему. Декоратор `admin_required` защищает только смену прав `POST /users/<id>/admin`. Гостя перенаправляют на `/login`, вошедшему без прав администратора на смену роли возвращается `403`.
*   Кнопки подписки на странице `/users`. Перед отрисовкой таблицы сервис запрашивает `GET {FEED_SERVICE_URL}/internal/following` с cookie сессии и таймаутом 5 с. Адрес берётся из `FEED_SERVICE_URL` (в Docker Compose — `http://feed-service:5000`, в Aspire — конечная точка контейнера ленты). Если лента недоступна или ответ не `200`, таблица всё равно открывается, а в чужих строках остаётся «Подписаться».
*   Внутренний поиск `GET /internal/users?ids=1,3`: JSON `[{"id", "username"}]` в порядке запроса, ненайденные пропускаются. Пустой `ids` — `[]`, без сессии — `401`. Шлюз путь не выпускает. Им пользуется сервис ленты для рядов «Подписки» и «Подписчики». Поиск по логину остаётся на `GET /internal/users/<username>`.
*   Назначение владельца первому зарегистрированному пользователю: в `register()` перед проверкой «таблица пуста» берётся транзакционная блокировка `pg_advisory_xact_lock(hashtext('users_owner_lock'))`, поэтому два одновременных запроса не создадут двух владельцев. Блокировка снимается при `commit()`.
*   Автоматическая миграция схемы в `_init_db`: после `db.create_all()` выполняется идемпотентная команда `ALTER TABLE "user" ADD COLUMN IF NOT EXISTS ...` для колонок `is_owner` и `is_admin`. Если пользователи уже есть, а владельца нет, владельцем (и администратором) назначается пользователь с наименьшим `id`.
*   Защита владельца: его роль нельзя изменить через интерфейс (`400`), поле `password_hash` в списке пользователей не выводится.

## UML: Диаграмма классов

```mermaid
classDiagram
    class User {
        +int id
        +string username
        +string password_hash
        +bool is_owner
        +bool is_admin
    }
    
    class AuthRoutes {
        +register()
        +login()
        +dashboard()
        +logout()
        +users()
        +followed_author_ids()
        +set_admin(user_id)
        +internal_me()
        +internal_users()
        +internal_user(username)
    }
    
    class EventsPublisher {
        +publish_user_registered(username)
    }
    
    AuthRoutes ..> User : Создает / Читает
    AuthRoutes ..> EventsPublisher : Вызывает при регистрации
```

## UML: Диаграмма последовательности (Регистрация)

```mermaid
sequenceDiagram
    actor User as Клиент
    participant GW as API Gateway
    participant Auth as Auth Service
    participant DB as PostgreSQL (usersdb)
    participant NATS as NATS JetStream
    
    User->>GW: POST /register (username, password)
    GW->>Auth: POST /register (username, password)
    Auth->>DB: Проверка уникальности username
    DB-->>Auth: Пользователь не найден
    
    Auth->>Auth: Хеширование пароля (scrypt)
    Auth->>DB: Сохранение нового User
    DB-->>Auth: Успешно сохранено
    
    Auth->>NATS: publish("user.registered", {"username": "..."})
    NATS-->>Auth: ACK (сообщение сохранено)
    
    Auth-->>GW: 302 перенаправление на /login
    GW-->>User: 302 перенаправление на /login
```

Для первого пользователя перед сохранением дополнительно выполняется `pg_advisory_xact_lock`, а новому `User` выставляются `is_owner = true` и `is_admin = true`.

## UML: Диаграмма последовательности (Список пользователей)

```mermaid
sequenceDiagram
    actor User as Вошедший пользователь
    participant GW as API Gateway
    participant Auth as Auth Service
    participant Feed as Feed Service
    participant DB as PostgreSQL

    User->>GW: GET /users
    GW->>Auth: GET /users
    Auth->>Feed: GET /internal/following (cookie, 5 с)
    alt Лента ответила 200
        Feed-->>Auth: {"ids": ["1", "3"]}
    else Лента недоступна
        Feed-->>Auth: ошибка, список пуст
    end
    Auth->>DB: Все пользователи по id
    DB-->>Auth: строки таблицы
    Auth-->>GW: HTML, в чужой строке Подписаться или Отписаться
    GW-->>User: 200 HTML
```

## UML: Диаграмма последовательности (Назначение администратора администратором)

```mermaid
sequenceDiagram
    actor Admin as Администратор
    participant GW as API Gateway
    participant Auth as Auth Service
    participant DB as PostgreSQL (usersdb)
    
    Admin->>GW: POST /users/id/admin (is_admin=1)
    GW->>Auth: POST /users/id/admin (is_admin=1)
    Auth->>Auth: admin_required: проверка current_user.is_admin
    Auth->>DB: Поиск User по id
    DB-->>Auth: User найден (иначе 404)
    Auth->>Auth: Цель не владелец (иначе 400)
    Auth->>DB: Обновление is_admin и commit
    DB-->>Auth: Успешно сохранено
    Auth-->>GW: 302 перенаправление на /users
    GW-->>Admin: 302 перенаправление на /users
```

## 🛠 Технологический стек и стиль кода

*   **Язык:** Python 3.11
*   **Фреймворк:** Flask 3.0.3
*   **СУБД и ORM:** PostgreSQL (база `usersdb`), `Flask-SQLAlchemy` 3.1.1, драйвер `psycopg[binary]` 3.2.3
*   **Аутентификация:** `Flask-Login` 0.6.3
*   **Брокер сообщений:** `nats-py` 2.9.0 (публикация в NATS JetStream)
*   **Стиль кода:** 
    *   Строгое соблюдение **PEP 8** и актуального API SQLAlchemy 2.0 (`db.session.get(User, int(user_id))`).
    *   Форматирование через `black`, статический анализ через `ruff`.
    *   Функции и переменные: `snake_case`.
    *   Классы: `PascalCase`.
    *   Константы: `UPPER_SNAKE_CASE` (например, `NATS_URL`, `DATABASE_URL`).
*   **Безопасность:** Хеширование паролей обязательно через `werkzeug.security` (`VARCHAR(255)` для хешей `scrypt`).