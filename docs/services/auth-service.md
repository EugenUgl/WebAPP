# 🔐 Auth Backend Service

## Описание
Микросервис регистрации и входа. Изолирован от внешнего мира (доступен только через шлюз и внутри сети контейнеров). Хранит учётные записи в PostgreSQL (`usersdb`). Страницы кабинета (`/dashboard`, `/users`, `/logout`) отдаёт `user-profile-service`. Оба процесса поднимают Flask-Security-Too `5.9.2` с одним `SECRET_KEY`, одним `SECURITY_PASSWORD_SALT` и моделью из пакета `shared-auth`. В сессии лежит `fs_uniquifier`, не числовой `id`.

## Ответственности
*   Регистрация новых пользователей (хеширование паролей через `werkzeug.security`, поле `password_hash` длиной до 255 символов для хешей `scrypt`).
*   Аутентификация: пароль проверяется `werkzeug` (`scrypt`), затем `flask_security.login_user` открывает сессию. Хешер Flask-Security не используется, чтобы старые хеши подходили без смены.
*   Хранение данных в PostgreSQL (база `usersdb`, через `Flask-SQLAlchemy` и драйвер `psycopg`).
*   Формирование URI базы данных из переменных окружения (`DATABASE_URL` в Docker Compose или разбор строки `ConnectionStrings__usersdb` формата ADO.NET в .NET Aspire), проверка соединения (`pool_pre_ping`) и повторные попытки инициализации схемы при старте контейнера.
*   Публикация события `user.registered` в брокер NATS JetStream после успешной регистрации.
*   Флаги `is_owner` и `is_admin` задаются при регистрации. Смена прав и страница `/users` живут в кабинете. Владельца назначает только этот сервис.
*   Внутренний поиск `GET /internal/users?ids=1,3`: JSON `[{"id", "username"}]` в порядке запроса, ненайденные пропускаются. Пустой `ids` — `[]`, без сессии — `401`. Шлюз путь не выпускает. Им пользуется сервис ленты для рядов «Подписки» и «Подписчики». Поиск по логину остаётся на `GET /internal/users/<username>`.
*   Назначение владельца первому зарегистрированному пользователю: в `register()` перед проверкой «таблица пуста» берётся транзакционная блокировка `pg_advisory_xact_lock(hashtext('users_owner_lock'))`, поэтому два одновременных запроса не создадут двух владельцев. Блокировка снимается при `commit()`.
*   Автоматическая миграция схемы в `_init_db`: после `db.create_all()` добавляются колонки `is_owner`, `is_admin` и, для уже существующей таблицы, `fs_uniquifier` (старым строкам проставляется уникальное значение). Кабинет схему не меняет. Если пользователи уже есть, а владельца нет, владельцем (и администратором) назначается пользователь с наименьшим `id`.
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

Страницу отдаёт кабинет. Авторизация в этом сценарии не участвует.

```mermaid
sequenceDiagram
    actor User as Вошедший пользователь
    participant GW as API Gateway
    participant Profile as User Profile
    participant Feed as Feed Service
    participant DB as PostgreSQL

    User->>GW: GET /users
    GW->>Profile: GET /users
    Profile->>Feed: GET /internal/following (cookie, 5 с)
    alt Лента ответила 200
        Feed-->>Profile: {"ids": ["1", "3"]}
    else Лента недоступна
        Feed-->>Profile: ошибка, список пуст
    end
    Profile->>DB: Все пользователи по id
    DB-->>Profile: строки таблицы
    Profile-->>GW: HTML, в чужой строке Подписаться или Отписаться
    GW-->>User: 200 HTML
```

## UML: Диаграмма последовательности (Назначение администратора администратором)

```mermaid
sequenceDiagram
    actor Admin as Администратор
    participant GW as API Gateway
    participant Profile as User Profile
    participant DB as PostgreSQL (usersdb)
    
    Admin->>GW: POST /users/id/admin (is_admin=1)
    GW->>Profile: POST /users/id/admin (is_admin=1)
    Profile->>Profile: admin_required: проверка current_user.is_admin
    Profile->>DB: Поиск User по id
    DB-->>Profile: User найден (иначе 404)
    Profile->>Profile: Цель не владелец (иначе 400)
    Profile->>DB: Обновление is_admin и commit
    DB-->>Profile: Успешно сохранено
    Profile-->>GW: 302 перенаправление на /users
    GW-->>Admin: 302 перенаправление на /users
```

## 🛠 Технологический стек и стиль кода

*   **Язык:** Python 3.11
*   **Фреймворк:** Flask 3.1.3
*   **СУБД и ORM:** PostgreSQL (база `usersdb`), `Flask-SQLAlchemy` 3.1.1, драйвер `psycopg[binary]` 3.2.3
*   **Аутентификация:** Flask-Security-Too 5.9.2, общая с кабинетом через пакет `shared-auth`. Пароль проверяет `werkzeug`
*   **Брокер сообщений:** `nats-py` 2.9.0 (публикация в NATS JetStream)
*   **Стиль кода:** 
    *   Строгое соблюдение **PEP 8** и актуального API SQLAlchemy 2.0 (`db.session.get(User, int(user_id))`).
    *   Форматирование через `black`, статический анализ через `ruff`.
    *   Функции и переменные: `snake_case`.
    *   Классы: `PascalCase`.
    *   Константы: `UPPER_SNAKE_CASE` (например, `NATS_URL`, `DATABASE_URL`).
*   **Безопасность:** Хеширование паролей обязательно через `werkzeug.security` (`VARCHAR(255)` для хешей `scrypt`).