# 📜 Контракты взаимодействия

Документ описывает правила общения между сервисами. Любое изменение здесь требует синхронизации команд разработки.

## 1. HTTP Контракты (Синхронные)

Клиент общается с системой **только** через API Gateway (внешний порт 8080).

| Метод | Путь (через Gateway) | Назначение | Ответ (Успех) |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | Главная страница (отдает `frontend-service`) | `200 OK`, HTML |
| `GET` | `/register` | Форма регистрации (отдает `auth-backend`) | `200 OK`, HTML |
| `POST` | `/register` | Обработка регистрации | `302 Redirect` на `/login` |
| `GET` | `/login` | Форма входа (отдает `auth-backend`) | `200 OK`, HTML |
| `POST` | `/login` | Аутентификация | `302 Redirect` на `/user/profile` |
| `GET` | `/logout` | Выход из системы (отдает `auth-backend`) | `302 Redirect` на `/login` |
| `GET` | `/user/profile` | Личный кабинет (только для авторизованных) | `200 OK`, HTML |
| `POST` | `/user/profile/display-name` | Изменение отображаемого имени | `200 OK`, HTML |
| `GET` | `/user/change` | Форма смены пароля | `200 OK`, HTML |
| `POST` | `/user/change` | Обработка смены пароля | `302 Redirect` на `/user/profile` |
| `GET` | `/user/login` | Страница входа сервиса кабинета (для неавторизованных) | `200 OK`, HTML |
| `GET` | `/user/logout` | Выход из системы (сервис кабинета) | `302 Redirect` на `/logout` |

**Маршрутизация в шлюзе:** `/` → `frontend-service`; `/user/*` →
`user-profile-service`; все остальные пути → `auth-backend`.

## 2. Событийные Контракты (Асинхронные)

Взаимодействие через брокер **NATS JetStream**.

### Событие: `user.registered` (Регистрация пользователя)

*   **Издатель (Publisher):** `auth-backend`
*   **Подписчики (Subscribers):** `frontend-service` (и любые будущие сервисы)
*   **Транспорт:** NATS JetStream
*   **Stream Name:** `USER_EVENTS`
*   **Subject:** `user.registered`

**Схема полезной нагрузки (Payload JSON):**
```json
{
  "username": "string"
}
```

### Событие: `user.profile_updated` (Изменение профиля)

*   **Издатель (Publisher):** `user-profile-service`
*   **Подписчики (Subscribers):** любые сервисы, отслеживающие профиль
*   **Транспорт:** NATS JetStream
*   **Stream Name:** `USER_EVENTS`
*   **Subject:** `user.profile_updated`

**Схема полезной нагрузки (Payload JSON):**
```json
{
  "username": "string",
  "display_name": "string"
}
```

*Примечание:* Сообщение сохраняется на диск в NATS JetStream. Подписчики используют `Durable Consumer` (например, `frontend_consumer`), чтобы гарантированно получить события даже после перезапуска контейнера.

**Важно (общий поток):** оба события публикуются в **один** поток `USER_EVENTS`,
поэтому его список subject'ов обязан покрывать оба. Сервисы согласуют поток через
`shared_auth.events.ensure_stream`: если потока нет, он создаётся сразу со всеми
subject'ами; если он создан другим сервисом — дополняется недостающими. Без этого
событие отклоняется брокером с ошибкой `nats: no response from stream`.

## 3. Контракт общей сессии (Совместимость сервисов)

`auth-backend` и `user-profile-service` используют **одну БД** и **одну модель
пользователя**, поэтому к их конфигурации предъявляются жёсткие требования:

| Что должно совпадать | Почему |
| :--- | :--- |
| `SECRET_KEY` | Подпись cookie сессии: иначе сервис не расшифрует сессию другого. |
| `SESSION_COOKIE_NAME` | Имя cookie, которую передаёт браузер. |
| `SECURITY_PASSWORD_SALT` | Участвует в хешировании пароля (HMAC до хеша). |
| Модель пользователя (`shared_auth`) | Flask-Security кладёт в сессию `fs_uniquifier`; обе стороны обязаны его знать. |

Проверяется тестом `tests/user_profile/test_profile.py::test_cross_service_session_is_accepted`.