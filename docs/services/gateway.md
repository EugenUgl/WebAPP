# 🚪 API Gateway

## Описание
Единственная точка входа в систему (Single Point of Entry). Скрывает внутреннюю структуру Docker-сети от клиента. Написан на Flask. Выполняет роль обратного прокси (Reverse Proxy) и маршрутизатора.

## Ответственности
*   Принимать все входящие HTTP-запросы на порту 80 (снаружи — 8080).
*   Маршрутизировать запросы на основе URL:
    *   `/` -> `http://frontend-service:5000`
    *   `/feed` и `/feed/...` -> `http://feed-service:5000`
    *   `/dashboard`, `/users`, `/users/...`, `/logout` -> `http://user-profile-service:5000`
    *   `/internal` и `/internal/...` -> `404`, без проксирования
    *   Все остальные пути (`/login`, `/register`) -> `http://auth-backend:5000`
*   Пробрасывать заголовки (включая `Cookie` для сессий) и тело запроса.
*   Переписывать заголовки `Location` в ответах (редиректах), чтобы браузер не узнал внутренние IP-адреса контейнеров.

## UML: Диаграмма последовательности (Sequence Diagram)

Обработка запроса на авторизацию пользователя.

```mermaid
sequenceDiagram
    actor User
    participant GW as API Gateway
    participant Auth as Auth Backend
    
    User->>GW: POST /login (username, password)
    GW->>GW: Анализ пути (не '/', значит в Auth)
    GW->>Auth: POST /login (с заголовками и куки)
    
    alt Успешный вход
        Auth-->>GW: 302 Redirect (/dashboard) + Set-Cookie
        GW->>GW: Замена заголовка Location на localhost:8080
        GW-->>User: 302 Redirect (/dashboard) + Set-Cookie
    else Неверный пароль
        Auth-->>GW: 200 OK (HTML с ошибкой)
        GW-->>User: 200 OK (HTML с ошибкой)
    end
```

## 🛠 Технологический стек и стиль кода (Coding Style)

*   **Язык:** Python 3.11
*   **Фреймворк:** Flask 3.0.3 (используется как Reverse Proxy)
*   **Стиль кода:**
    *   Соблюдение **PEP 8**.
    *   Поскольку сервис небольшой, основной упор делается на обработку исключений (try/except) при сетевых запросах (`requests.exceptions.ConnectionError`).
    *   Функции и переменные: `snake_case`.
*   **Особенности:** Запрещено использовать тяжелые ORM или базы данных внутри шлюза. Шлюз должен оставаться максимально быстрым и "тонким".

## 🧪 Тестирование

Тесты шлюза лежат в `tests/gateway/test_gateway.py` (pytest + `unittest.mock`). Модуль импортируется как `gateway.gateway`, поэтому каталог `gateway/` оформлен пакетом (`__init__.py`).

Прогон в контейнере:

```bash
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

Образ для тестов — `gateway/Dockerfile.test`. Контекст сборки — корень проекта (нужны одновременно `gateway/` и `tests/`), зависимости — `gateway/requirements.txt` + `gateway/requirements-test.txt` (точные версии).

Покрытые сценарии: маршрутизация `/` → frontend, `/feed` и `/feed/...` → сервис ленты, `/dashboard` и `/users` → кабинет, `/internal/...` → `404` без проксирования, `/login` → auth, проброс заголовков (кроме `Host`), переписывание `Location` (включая адрес кабинета), ответ `502` при `ConnectionError`, передача тела запроса.
