# 🐳 .NET Aspire AppHost

## Описание

`WebApp.AppHost` — оркестратор развёртывания всей системы. Он описывает в одном C#-файле (`Program.cs`) все ресурсы: три Python-сервиса (`auth-backend`, `frontend-service`, `gateway`) и брокер **NATS JetStream**, поднимаемый в Docker-контейнере.

Это замена `docker-compose.yml` для локальной разработки: Aspire сам создаёт окружение, поднимает ресурсы в правильном порядке, прокидывает адреса между сервисами и даёт единую панель мониторинга.

## Ответственности

*   Описание топологии системы в `WebApp.AppHost/Program.cs`.
*   Запуск Python-сервисов в их виртуальных окружениях `.venv`.
*   Подъём контейнера NATS с включённым JetStream и постоянным томом.
*   Передача зависимостям адресов через переменные окружения.
*   Ожидание готовности ресурсов (`WaitFor`) перед запуском зависимых сервисов.
*   Панель мониторинга: состояние ресурсов, логи в реальном времени, трейсы.

## Требования

| Компонент | Версия |
| :--- | :--- |
| .NET SDK | **10.0** или новее (проект на `net10.0`) |
| Docker Desktop | запущен (для контейнера NATS) |
| Python | 3.11+ (для создания `.venv`) |

Пакеты NuGet (все **17.0.0**):

*   `Aspire.Hosting.AppHost`
*   `Aspire.Hosting.Dotnet`
*   `Aspire.Hosting.Nats`
*   `Aspire.Hosting.Python`

## 🚀 Запуск

### 1. Создать виртуальные окружения Python (один раз)

```bash
python -m venv flask-auth-service/.venv
python -m venv frontend-service/.venv
python -m venv gateway/.venv
```

### 2. Запустить AppHost

```bash
dotnet run --project WebApp.AppHost
```

Панель мониторинга: **http://localhost:15001** (профиль `http`) или **https://localhost:17001** (профиль `https`).

### 3. Открыть приложение

**http://localhost:8080** — точка входа (API Gateway).

## 📋 Ресурсы и порты

| Ресурс | Тип | Порт хоста | Назначение |
| :--- | :--- | :--- | :--- |
| `gateway` | Python-процесс | **8080** | Внешняя точка входа |
| `auth-backend` | Python-процесс | 5101 | Аутентификация, SQLite |
| `frontend-service` | Python-процесс | 5102 | Лендинг + подписчик JetStream |
| `nats` | Docker-контейнер | случайный | Брокер с JetStream |

> ⚠️ Порты 5001/5002 намеренно не используются — в этой системе их часто занимают другие контейнеры.

## UML: Диаграмма развертывания

```mermaid
flowchart TB
    subgraph Host["Хост-машина"]
        Dev[/"dotnet run --project WebApp.AppHost"/]
        Dash["Панель Aspire<br/>:15001"]

        subgraph Proc["Процессы Python (.venv)"]
            GW["gateway<br/>:8080"]
            AU["auth-backend<br/>:5101"]
            FE["frontend-service<br/>:5102"]
        end

        subgraph Docker["Docker"]
            NATS_C["nats:2.15<br/>JetStream"]
            Vol[("volume nats-data")]
        end
    end

    Dev --> Dash
    Dev --> Proc
    Dev --> Docker
    Browse([Браузер]) -->|":8080"| GW
    GW -->|AUTH_SERVICE_URL| AU
    GW -->|FRONTEND_SERVICE_URL| FE
    AU -->|ConnectionStrings__nats| NATS_C
    FE -->|ConnectionStrings__nats| NATS_C
    NATS_C --- Vol
```

## UML: Диаграмма последовательности (запуск)

```mermaid
sequenceDiagram
    participant Dev as Разработчик
    participant AH as AppHost
    participant DC as Docker
    participant PY as Python-сервисы

    Dev->>AH: dotnet run --project WebApp.AppHost
    AH->>AH: Проверка наличия .venv у сервисов
    AH->>DC: Запуск контейнера nats (WithJetStream)
    DC-->>AH: nats Running
    AH->>PY: auth-backend (WaitFor nats)
    AH->>PY: frontend-service (WaitFor nats)
    AH->>PY: gateway (WaitFor auth, frontend)
    PY-->>AH: Running
    AH-->>Dev: Панель http://localhost:15001
```

## 🔑 Передача переменных окружения

Ключевая часть конфигурации — переменные, которые Aspire передаёт сервисам:

| Сервис | Переменная | Источник |
| :--- | :--- | :--- |
| `gateway` | `AUTH_SERVICE_URL` | `authBackend.GetEndpoint("http")` |
| `gateway` | `FRONTEND_SERVICE_URL` | `frontendService.GetEndpoint("http")` |
| `auth-backend` | `ConnectionStrings__nats` | `WithReference(nats)` |
| `frontend-service` | `ConnectionStrings__nats` | `WithReference(nats)` |
| все | `PORT` | `WithHttpEndpoint(port: ..., env: "PORT")` |

Python-сервисы читают эти переменные в рантайме (`os.environ`), поэтому один и тот же код работает и в Docker Compose, и в Aspire.

## ⚠️ Важные технические решения

### 1. `AddExecutable` вместо `AddPythonApp`

Используется `AddExecutable` с **абсолютным путём** к интерпретатору сервиса:

```csharp
builder.AddExecutable("gateway",
    VenvPython("gateway"),                        // ...\gateway\.venv\Scripts\python.exe
    Path.Combine(repoRoot, "gateway"),             // рабочая директория
    "gateway.py")
```

**Почему не `AddPythonApp`:** на Windows `AddPythonApp` ищет `python` в `PATH`, где его перехватывает 0-байтовая заглушка Microsoft Store (`...\WindowsApps\python.exe`). Процесс завершается с кодом 9009, и ресурс уходит в `FailedToStart`. Абсолютный путь к `.venv\Scripts\python.exe` решает проблему.

### 2. Python читает `ConnectionStrings__nats`

Aspire инжектит NATS-строку подключения (с логином и паролем) в переменную `ConnectionStrings__nats`. В `app/events.py` и `frontend-service/app.py` реализован приоритет источников:

```python
NATS_URL = (
    os.environ.get("NATS_URL")              # Docker Compose
    or os.environ.get("ConnectionStrings__nats")   # Aspire
    or "nats://nats:4222"                          # значение по умолчанию
)
```

### 3. Таймауты обязательны

`AddNats` создаёт брокер **с аутентификацией**. Без учётных данных клиент получает `Authorization Violation`, а при недоступном хосте — уходит в бесконечный цикл переподключений. Поэтому в коде заданы:

*   `allow_reconnect=False`, `connect_timeout=2.0` при подключении;
*   `timeout=2.0` при публикации.

Без этих таймаутов `POST /register` зависал навсегда.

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
| Docker Compose (полный контейнерный режим) | `docker compose up --build -d` |

Код сервисов общий: адреса берутся из переменных окружения, значения по умолчанию рассчитаны на Docker Compose.
