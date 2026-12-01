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

### Единственный шаг

```bash
dotnet run --project WebApp.AppHost
```

Виртуальные окружения `.venv` и зависимости из `requirements.txt` **готовятся автоматически** — вручную ничего создавать не нужно.

Панель мониторинга: **http://localhost:15101** (профиль `http`) или **https://localhost:17101** (профиль `https`).

Приложение: **http://localhost:8080** — точка входа (API Gateway).

> **Если `python` не найден.** Поиск интерпретатора идёт в таком порядке:
>
> 1. Переменная `PYTHON_EXE` (если задана);
> 2. Каталоги из `PATH`, **кроме** `%LOCALAPPDATA%\Microsoft\WindowsApps`;
> 3. Стандартные места установки: `%LOCALAPPDATA%\Python\pythoncore-*\`, `%LOCALAPPDATA%\Programs\Python\Python3xx\`, `C:\Python3xx\`.
>
> Каждый кандидат реально запускается с `--version` — нерабочие отбрасываются. Если ничего не подошло, AppHost останавливается с понятным сообщением и подсказкой, как задать интерпретатор явно:
>
> ```powershell
> $env:PYTHON_EXE = 'C:\Python312\python.exe'
> dotnet run --project WebApp.AppHost
> ```

> ⚠️ **Почему `WindowsApps` исключён.** `python.exe` в этом каталоге — псевдоним Microsoft Store. Он может успешно отвечать на `--version`, однако DCP (оркестратор Aspire) не в состоянии создать для него процесс (`could not assign process to cleanup job: Access is denied`), и шаг создания venv падает.

## ⚙️ Автоматическая подготовка окружения Python

Для каждого из трёх сервисов AppHost регистрирует три ресурса, которые видны в панели:

| Шаг | Ресурс в панели | Команда |
| :--- | :--- | :--- |
| 1. Создание venv | `<сервис>-venv` | `python -m venv <сервис>/.venv` |
| 2. Установка зависимостей | `<сервис>-deps` | `.venv\Scripts\python.exe -m pip install -r requirements.txt` |
| 3. Запуск приложения | `<сервис>` | `.venv\Scripts\python.exe run.py` (или `app.py` / `gateway.py`) |

Связь шагов обеспечивает `WaitForCompletion`: следующий шаг стартует только после успешного завершения предыдущего (код выхода `0`). Поэтому приложение никогда не запускается с пустым или неполным `.venv`.

**Особенности поведения:**

*   Логи каждого шага доступны в панели Aspire — при ошибке установки видно точное сообщение pip.
*   `pip install` выполняется идемпотентно: если всё уже установлено, шаг завершается за доли секунды.
*   Если `.venv` повреждён, шаг `venv` пересоздаст его при следующем запуске.
*   Шаги исключены из манифеста (`ExcludeFromManifest`) — они существуют только для локальной разработки и не попадают в артефакты развёртывания.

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
        Dash["Панель Aspire<br/>:15101"]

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
    participant PY as Python

    Dev->>AH: dotnet run --project WebApp.AppHost
    AH->>AH: Поиск python (PYTHON_EXE → PATH)
    AH->>DC: Запуск контейнера nats (WithJetStream)
    DC-->>AH: nats Running

    loop Для каждого сервиса
        AH->>PY: <svc>-venv: python -m venv .venv
        PY-->>AH: код 0
        AH->>PY: <svc>-deps: pip install -r requirements.txt
        PY-->>AH: код 0
        AH->>PY: <svc>: запуск приложения (WaitForCompletion)
        PY-->>AH: Running
    end

    AH-->>Dev: Панель http://localhost:15101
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
