# 🔗 Shared Auth Package

## Описание
Общий пакет (`shared-auth/shared_auth`) для сервисов идентичности: Auth Backend и
User Profile Service. Вынесен в отдельный модуль, потому что оба сервиса обязаны
использовать **одну и ту же** модель пользователя и одинаковые настройки
Flask-Security — иначе сессия не будет общей, а хеши паролей окажутся
несовместимыми.

## Ответственности
*   `models.define_models(db)` — объявление моделей `User` и `Role` (на базе
    `flask_security.models.fsqla_v3`).
*   `identity.init_identity(app, db, ...)` — подключение Flask-Security.
*   `identity.create_user(...)` — создание пользователя с корректным хешем пароля.
*   `identity.login_and_commit(...)` — вход в сессию с фиксацией изменений.
*   `identity.get_datastore()` / `identity.get_current_user()` — доступ к датастору
    и текущему пользователю.
*   `config.apply_identity_config(...)` — единые настройки для обоих сервисов.
*   `events.publish(...)` / `events.ensure_stream(...)` — согласованная публикация
    событий в общий поток NATS `USER_EVENTS`.

## UML: Диаграмма классов (Class Diagram)

```mermaid
classDiagram
    class define_models {
        <<function>>
        +define_models(db)
    }
    class init_identity {
        <<function>>
        +init_identity(app, db, register_blueprint, unauth_endpoint)
    }
    class create_user {
        <<function>>
        +create_user(datastore, username, email, password)
    }
    class login_and_commit {
        <<function>>
        +login_and_commit(db, user, authn_via)
    }
    class get_datastore {
        <<function>>
        +get_datastore()
    }
    class apply_identity_config {
        <<function>>
        +apply_identity_config(app, ...)
    }
    class ensure_stream {
        <<function>>
        +ensure_stream(js)
    }
    class publish {
        <<function>>
        +publish(subject, payload)
    }
    class User {
        +int id
        +string email
        +string username
        +string password
        +bool active
        +string fs_uniquifier
        +string display_name
    }
    class Role {
        +int id
        +string name
    }
    
    define_models ..> User : Создает
    define_models ..> Role : Создает
    init_identity ..> define_models : Использует
    create_user ..> User : Создает
    login_and_commit ..> User : Пишет в сессию
    publish ..> ensure_stream : Согласует поток
```

## ⚠️ Ловушки библиотеки, которые скрыты в этом пакете

| Ловушка | Что произойдёт без обёртки |
| :--- | :--- |
| `datastore.create_user` **не хеширует пароль** | Пароль сохранится открытым текстом, без ошибки. Поэтому нужен `create_user` из пакета. |
| `Security(..., register_blueprint=False)` ломает `@auth_required` | Стандартный обработчик не может построить `security.login` и падает с `BuildError`. `init_identity` подменяет его на редирект к странице входа сервиса. |
| В сессию пишется `fs_uniquifier`, а не `id` | Если войти через `flask_login.login_user`, сервис кабинета не найдёт пользователя. Поэтому есть `login_and_commit`. |
| Прямое создание `User(...)` | Падает с `NOT NULL constraint failed: user.active`: обязательные поля проставляет только датастор. |
| `add_stream` со своим набором subject'ов | Если сервис создаст поток `USER_EVENTS` без subject'ов соседа, события будут отклоняться с `nats: no response from stream`. `ensure_stream` создаёт поток со всеми subject'ами и дополняет уже существующий. |

## 🛠 Технологический стек

*   **Язык:** Python 3.11
*   **Библиотека:** Flask-Security-Too 5.9.2