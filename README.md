# 🐳 Микросервисная архитектура с Event-Driven подходом

Учебный проект, демонстрирующий построение отказоустойчивой микросервисной архитектуры с использованием API Gateway, изолированных сервисов и асинхронного брокера сообщений (NATS JetStream).

## 🚀 Быстрый старт

### Вариант 1 — Docker Compose

1. Убедитесь, что у вас установлен и запущен **Docker Desktop**.
2. В корне проекта (где лежит `docker-compose.yml`) выполните:
   ```bash
   docker compose up --build -d
   ```
3. Откройте браузер и перейдите по адресу: **http://localhost:8080**.
4. Чтобы увидеть работу событийной модели, откройте логи фронтенда:
   ```bash
   docker compose logs -f frontend-service
   ```

### Вариант 2 — .NET Aspire (для локальной разработки)

Требуется **.NET SDK 10.0+** и запущенный **Docker Desktop**. Python на хосте не требуется: Aspire собирает сервисы в контейнеры из их `Dockerfile`.

1. Запустите AppHost:
   ```bash
   dotnet run --project WebApp.AppHost
   ```
   По умолчанию используется профиль `https`. При необходимости можно запустить профиль `http`:
   ```bash
   dotnet run --project WebApp.AppHost --launch-profile http
   ```
2. Приложение будет доступно по адресу **http://localhost:8080**.
3. Панель мониторинга .NET Aspire доступна по адресам:
   * **https://localhost:17101** — профиль `https` (по умолчанию);
   * **http://localhost:15101** — профиль `http`.
4. Войдите в панель мониторинга с помощью токена: при запуске AppHost выводит в консоль готовую ссылку вида `https://localhost:17101/login?t=<токен>` (для профиля `http` — `http://localhost:15101/login?t=<токен>`). Достаточно перейти по этой ссылке либо скопировать значение токена в форму входа на странице панели. При каждом перезапуске AppHost создаёт новый токен.
5. В панели мониторинга:
   * в разделе **`All resources`** показаны все запущенные ресурсы и их состояние: `postgres`, `usersdb`, `booksdb`, `elasticsearch`, `nats`, `flask-auth-service`, `feed-service`, `books-service`, `frontend-service`, `gateway`;
   * в разделе **`Console logs`** доступны журналы каждого ресурса в реальном времени.

Подробнее — [docs/services/aspire-apphost.md](docs/services/aspire-apphost.md).

## 🧪 Тесты

Тесты API Gateway запускаются в отдельном контейнере:

```bash
docker compose -f docker-compose.test.yml up --build --abort-on-container-exit
```

## 🗄 Данные

Данные пользователей хранятся в базе `usersdb` в отдельном контейнере **PostgreSQL** с постоянным томом Docker (`postgres_data` в Docker Compose и том данных `WithDataVolume()` в .NET Aspire). Схема таблиц создаётся автоматически при первом старте сервиса авторизации (`db.create_all()`), а недостающие колонки ролей добавляются в уже существующие базы при старте.

Посты и подписки хранит **Elasticsearch** (индексы `feeds` и `network`, том `es_data`). Их читает сервис ленты.

## 👑 Роли пользователей

*   **Владелец** — первый зарегистрированный пользователь. Он же администратор, владелец в системе всегда один, его роль нельзя изменить.
*   **Администратор** — на странице **http://localhost:8080/users** назначает и снимает права администратора.
*   **Пользователь** — видит тот же список (ссылка «Пользователи» в личном кабинете), но смену ролей получает `403`.

Список открыт любому вошедшему. Назначать и снимать права администратора может администратор, включая владельца. В чужих строках кнопка «Подписаться» или «Отписаться». Подробнее — [docs/contracts.md](docs/contracts.md).

## Ленты

В личном кабинете у каждого вошедшего пользователя две вкладки:

*   **Домашняя лента** (`/feed/home`) — посты, которые опубликовал он сам, и над ними ряд «Подписчики».
*   **Лента** (`/feed`) — все посты пользователей, на которых он подписан, в том числе опубликованные до подписки. Свои посты сюда не входят.

Движок — библиотека ElasticFeeds. Подробнее — [docs/services/feed-service.md](docs/services/feed-service.md).

## 📚 Документация

Вся подробная документация проекта находится в папке `docs/`:

*   [Архитектура проекта и UML-диаграммы](docs/architecture.md)
*   [Контракты (HTTP API и события NATS)](docs/contracts.md)
*   **Описание микросервисов:**
    *   [API Gateway](docs/services/gateway.md)
    *   [Auth Backend](docs/services/auth-service.md)
    *   [Личный кабинет](docs/services/user-profile-service.md)
    *   [Frontend Service](docs/services/frontend-service.md)
    *   [Сервис ленты](docs/services/feed-service.md)
    *   [Сервис книг](docs/services/books-service.md)
    *   [.NET Aspire AppHost (оркестратор)](docs/services/aspire-apphost.md)

## 🛠 Технологический стек
*   **Язык:** Python 3.11 (базовый образ `python:3.11.9-slim`)
*   **Веб-фреймворк:** Flask 3.0.3 (шлюз, лента, фронтенд); Flask 3.1.3 у авторизации и кабинета
*   **HTTP-клиент (шлюз):** requests 2.31.0
*   **ORM:** Flask-SQLAlchemy 3.1.1
*   **СУБД:** PostgreSQL 16 (образ `postgres:16.4-alpine`), драйвер `psycopg` 3.2.3
*   **Аутентификация:** Flask-Security-Too 5.9.2 (общая сессия авторизации и кабинета). Пароли считает `werkzeug` (`scrypt`)
*   **Брокер сообщений:** NATS 2.14 (JetStream), клиент `nats-py` 2.9.0
*   **Лента:** ElasticFeeds `stable-9.2.1`, Elasticsearch 9.2.1
*   **Читалка:** epub.js 0.3.93 и JSZip 3.7.1 в образе сервиса книг. Эта сборка epub.js ждёт глобальный JSZip, поэтому оба файла лежат в репозитории
*   **Тесты:** pytest 8.2.0, pytest-mock 3.14.0
*   **Оркестрация (dev):** .NET Aspire 17.0.0 на .NET 10
*   **Контейнеризация:** Docker, Docker Compose

Все версии зависимостей зафиксированы в `requirements.txt` каждого сервиса, чтобы сборки были воспроизводимыми.

