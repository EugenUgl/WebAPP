# 👤 User Profile Service

## Описание
Микросервис личного кабинета. Отвечает за страницы профиля пользователя и смену
пароля. Изолирован от внешнего мира (доступен только через Gateway и внутри
Docker-сети).

## Ответственности
*   Отображение личного кабинета (`/user/profile`) только для авторизованных.
*   Изменение отображаемого имени пользователя.
*   Смена пароля (стандартная страница Flask-Security `/user/change`).
*   Выход из системы (`/user/logout`).
*   Публикация события `user.profile_updated` в NATS JetStream.

## 🔗 Общая модель пользователя
Сервис работает с **той же таблицей `user`**, что и Auth Backend: он читает
общую БД (`DATABASE_URL`) и использует общий пакет `shared_auth`. Это
обязательное условие — см. раздел «Единый вход» ниже.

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
        +string display_name
    }
    
    class ProfileRoutes {
        +index()
        +update_display_name()
    }
    
    class EventsPublisher {
        +publish_profile_updated(username, display_name)
    }
    
    class SharedAuth {
        <<package>>
        +define_models(db)
        +init_identity(app, db)
        +create_user(datastore, ...)
        +login_and_commit(db, user)
    }
    
    ProfileRoutes ..> User : Читает / Обновляет
    ProfileRoutes ..> EventsPublisher : Вызывает при смене имени
    ProfileRoutes ..> SharedAuth : Использует
```

## UML: Диаграмма последовательности (Открытие кабинета)

```mermaid
sequenceDiagram
    participant User as Браузер
    participant GW as API Gateway
    participant Profile as User Profile Service
    participant DB as Общая БД
    
    User->>GW: GET /user/profile (cookie сессии)
    GW->>GW: Путь начинается с "user/" → сервис кабинета
    GW->>Profile: GET /user/profile
    
    Profile->>Profile: Flask-Security разрешает fs_uniquifier из сессии
    Profile->>DB: SELECT * FROM user WHERE fs_uniquifier = ?
    DB-->>Profile: Запись пользователя
    
    alt Пользователь найден
        Profile-->>GW: 200 OK (HTML кабинета)
        GW-->>User: 200 OK (HTML кабинета)
    else Сессия отсутствует или недействительна
        Profile-->>GW: 302 Redirect на /user/login
        GW->>GW: Перезапись Location на адрес шлюза
        GW-->>User: 302 Redirect на /user/login
    end
```

## 🔐 Единый вход (Shared Session)

Flask-Security хранит в сессии **`fs_uniquifier`**, а не числовой `id`
(см. `UserMixin.get_id()`). Поэтому:

*   Auth Backend выполняет вход через `flask_security.login_user`, а не через
    `flask_login.login_user` — иначе в сессию попадёт `id`, и кабинет не найдёт
    пользователя.
*   Оба сервиса обязаны иметь одинаковые `SECRET_KEY` и `SESSION_COOKIE_NAME`.
*   Оба сервиса обязаны иметь одинаковую модель пользователя (пакет `shared_auth`).

Cookie сессии, выданная при входе, подходит обоим сервисам, поэтому браузер
остаётся авторизованным при переходе из Auth Backend в кабинет.

## ⚙️ Конфигурация

| Переменная | Обязательная | По умолчанию | Описание |
| :--- | :---: | :--- | :--- |
| `SECRET_KEY` | Нет (обязательно в проде) | `dev-secret-key-change-me` | Ключ подписи сессий. Должен совпадать с Auth Backend. |
| `SECURITY_PASSWORD_SALT` | Да | `dev-password-salt-change-me` | Соль подписи пароля Flask-Security. Должна совпадать с Auth Backend. |
| `DATABASE_URL` | Нет | `sqlite:////data/app.db` | Общая БД пользователей. |
| `NATS_URL` | Нет | `nats://nats:4222` | Адрес брокера NATS JetStream. |

### Особенности настройки Flask-Security

*   `SECURITY_URL_PREFIX = "/user"` — стандартные страницы библиотеки
    (`/user/login`, `/user/change`, `/user/logout`) не конфликтуют с `/login` и
    `/register` из Auth Backend.
*   `SECURITY_LOGOUT_METHODS = ["GET", "POST"]` — выход доступен по ссылке.
*   `SECURITY_SEND_PASSWORD_CHANGE_EMAIL = False` — почтовый бэкенд не подключён;
    при `True` смена пароля пыталась бы отправить письмо и падала.
*   Регистрация и восстановление пароля выключены: ими владеет Auth Backend.

## 🛠 Технологический стек и стиль кода (Coding Style)

*   **Язык:** Python 3.11
*   **Фреймворк:** Flask 3.1.2
*   **Аутентификация:** Flask-Security-Too 5.9.2 (extra `fsqla,common`)
*   **Стиль кода:** PEP 8, форматирование `black`, линтинг `ruff`.