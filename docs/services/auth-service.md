# 🔐 Auth Backend Service

## Описание
Микросервис, отвечающий за управление пользователями, безопасность и аутентификацию. Изолирован от внешнего мира (доступен только через Gateway и внутри Docker-сети).

## Ответственности
*   Регистрация новых пользователей (хеширование паролей через Flask-Security).
*   Аутентификация (проверка паролей, создание сессий).
*   Хранение данных в **общей** БД (через Flask-SQLAlchemy), которую также читает
    сервис личного кабинета.
*   Публикация события `user.registered` в брокер NATS JetStream после успешной регистрации.

## UML: Диаграмма классов (Class Diagram)

```mermaid
classDiagram
    class User {
        +int id
        +string email
        +string username
        +string password
        +bool active
        +string fs_uniquifier
    }
    
    class AuthRoutes {
        +register()
        +login()
        +logout()
    }
    
    class EventsPublisher {
        +publish_user_registered(username)
    }
    
    class SharedAuth {
        <<package>>
        +create_user(datastore, ...)
        +login_and_commit(db, user)
        +get_datastore()
    }
    
    AuthRoutes ..> User : Создает / Читает
    AuthRoutes ..> EventsPublisher : Вызывает при регистрации
    AuthRoutes ..> SharedAuth : Использует
```

## UML: Диаграмма последовательности (Регистрация)

```mermaid
sequenceDiagram
    participant GW as API Gateway
    participant Auth as Auth Service
    participant DB as Общая БД
    participant NATS as NATS JetStream
    
    GW->>Auth: POST /register (username, email, password)
    Auth->>DB: Проверка: существует ли username/email?
    DB-->>Auth: Нет, не существуют
    
    Auth->>Auth: hash_password (Flask-Security)
    Auth->>DB: Сохранение нового User (+ active, fs_uniquifier)
    DB-->>Auth: Успешно сохранено
    
    Auth->>NATS: publish("user.registered", {"username": "..."})
    NATS-->>Auth: ACK (Сообщение сохранено)
    
    Auth-->>GW: 302 Redirect на /login
    GW-->>User: 302 Redirect на /login
```

## 🔐 Единый вход
Вход выполняется через `flask_security.login_user` (обёртка `login_and_commit` из
`shared_auth`). Это обязательно: в сессию должен попасть `fs_uniquifier`, а не
числовой `id` — иначе сервис личного кабинета не найдёт пользователя.

После успешного входа пользователь перенаправляется на `/user/profile`, который
обслуживает `user-profile-service`.

## 🛠 Технологический стек и стиль кода (Coding Style)

*   **Язык:** Python 3.11
*   **Фреймворк:** Flask 3.1.2
*   **Аутентификация:** Flask-Security-Too 5.9.2 (extra `fsqla,common`)
*   **Стиль кода:** 
    *   Строгое соблюдение **PEP 8**.
    *   Форматирование через `black`, линтинг через `ruff`.
    *   Функции и переменные: `snake_case`.
    *   Классы: `PascalCase`.
    *   Константы: `UPPER_SNAKE_CASE` (например, `NATS_URL`).
*   **Безопасность:** Хеширование паролей выполняется только через Flask-Security
    (обёртка `shared_auth.create_user`).

## ⚙️ Конфигурация

Сервис читает следующие переменные окружения:

| Переменная | Обязательная | По умолчанию | Описание |
| :--- | :---: | :--- | :--- |
| `SECRET_KEY` | Нет (обязательно в проде) | `dev-secret-key-change-me` | Ключ подписи сессий Flask. В продакшене должен задаваться через окружение (`.env` / Docker), **не** храниться в коде. Должен совпадать с `user-profile-service`. |
| `SECURITY_PASSWORD_SALT` | Да | `dev-password-salt-change-me` | Соль подписи пароля Flask-Security. Должна совпадать с `user-profile-service`. |
| `DATABASE_URL` | Нет | `sqlite:////data/app.db` | Общая БД пользователей (том `userdb`). |
| `NATS_URL` | Нет | `nats://nats:4222` | Адрес брокера NATS JetStream. |