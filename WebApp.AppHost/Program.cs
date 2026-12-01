using Aspire.Hosting;
using Aspire.Hosting.ApplicationModel;
using WebApp.AppHost;

// Точка входа .NET Aspire AppHost: описывает всю систему из трёх Python-сервисов
// и брокера NATS JetStream.
//
// Запуск:  dotnet run --project WebApp.AppHost
// Панель:  https://localhost:17101 (профиль https) или http://localhost:15101 (профиль http)
//
// Виртуальные окружения .venv и зависимости из requirements.txt готовятся
// автоматически — см. раздел «Подготовка окружения Python».
var builder = DistributedApplication.CreateBuilder(args);

// Корень репозитория (на уровень выше каталога AppHost).
var repoRoot = Path.GetFullPath(Path.Combine(builder.AppHostDirectory, ".."));

// --- Брокер сообщений -------------------------------------------------------
// Aspire поднимает официальный образ NATS с JetStream.
// WithDataVolume сохраняет стримы и сообщения между перезапусками.
var nats = builder.AddNats("nats")
    .WithJetStream()
    .WithDataVolume();

// --- Подготовка окружения Python --------------------------------------------
// Для каждого сервиса выполняются шаги ДО запуска приложения:
//
//   1. <svc>-venv — python -m venv .venv  (выполняется всегда: идемпотентно)
//   2. <svc>-deps — .venv\Scripts\python.exe -m pip install -r requirements.txt
//   3. приложение стартует через WaitForCompletion(шаг 2)
//
// Шаги видны в панели Aspire как отдельные ресурсы, их логи доступны там же.
var pythonExe = PythonLocator.FindBasePython() ?? ThrowNoPython();

// Без рабочего интерпретатора шаги создания venv гарантированно упадут
// (DCP не может запустить заглушку Microsoft Store), поэтому лучше
// остановиться сразу с понятным сообщением, чем показывать три
// FailedToStart без объяснения причины.
static string ThrowNoPython()
{
    Console.WriteLine();
    Console.WriteLine("============================================================");
    Console.WriteLine(" Python не найден.");
    Console.WriteLine();
    Console.WriteLine(" 1. Установите Python 3.11+ (https://www.python.org/downloads/);");
    Console.WriteLine(" 2. Или укажите путь к интерпретатору в переменной PYTHON_EXE:");
    Console.WriteLine(@"       $env:PYTHON_EXE = 'C:\Python312\python.exe'");
    Console.WriteLine();
    Console.WriteLine(" Python-сервисы без интерпретатора запустить нельзя.");
    Console.WriteLine("============================================================");
    Console.WriteLine();

    throw new InvalidOperationException(
        "Python не найден. Установите Python 3.11+ или задайте переменную PYTHON_EXE.");
}

// Общая обвязка: создаёт <svc>-venv и <svc>-deps и возвращает builder приложения.
IResourceBuilder<ExecutableResource> AddPythonService(string serviceDir, string script)
{
    var appDir = Path.Combine(repoRoot, serviceDir);
    var venvDir = Path.Combine(appDir, ".venv");
    var venvPython = Path.Combine(venvDir, "Scripts", "python.exe");
    var requirements = Path.Combine(appDir, "requirements.txt");

    // Шаг 1: venv.
    // `python -m venv` не пересоздаёт существующие скрипты-привязки, но всё
    // равно поднимает окружение заново, поэтому шаг выполняется всегда —
    // это гарантирует единообразное поведение на чистой машине и после
    // случайного повреждения .venv.
    var venvStep = builder.AddExecutable(
            $"{serviceDir}-venv",
            pythonExe,
            appDir,
            "-m", "venv", venvDir)
        .ExcludeFromManifest();

    // Шаг 2: зависимости. Запускается интерпретатором из venv, поэтому ставит
    // пакеты именно в него. pip пропускает уже установленные версии.
    var depsStep = builder.AddExecutable(
            $"{serviceDir}-deps",
            venvPython,
            appDir,
            "-m", "pip", "install", "--no-cache-dir",
            "--trusted-host", "pypi.org",
            "--trusted-host", "files.pythonhosted.org",
            "--trusted-host", "pypi.pythonhosted.org",
            "-r", requirements)
        .WaitForCompletion(venvStep)
        .ExcludeFromManifest();

    // Само приложение стартует только после успешной установки зависимостей.
    return builder.AddExecutable(serviceDir, venvPython, appDir, script)
        .WaitForCompletion(depsStep);
}

// --- Auth Backend -----------------------------------------------------------
// Flask-приложение (run.py).
// WithReference(nats) кладёт готовую строку подключения с логином и паролем
// в переменную ConnectionStrings__nats — её читает app/events.py.
var authBackend = AddPythonService("flask-auth-service", "run.py")
    .WithHttpEndpoint(port: 5101, env: "PORT")
    .WithReference(nats)
    .WaitFor(nats);

// --- Frontend Service -------------------------------------------------------
// Отдаёт лендинг и слушает поток событий user.registered из JetStream.
var frontendService = AddPythonService("frontend-service", "app.py")
    .WithHttpEndpoint(port: 5102, env: "PORT")
    .WithReference(nats)
    .WaitFor(nats);

// --- API Gateway ------------------------------------------------------------
// Единственная внешняя точка входа. Адреса внутренних сервисов Aspire
// передаёт через переменные окружения, которые читает gateway.py.
var gateway = AddPythonService("gateway", "gateway.py")
    .WithHttpEndpoint(port: 8080, env: "PORT")
    .WithEnvironment("AUTH_SERVICE_URL", authBackend.GetEndpoint("http"))
    .WithEnvironment("FRONTEND_SERVICE_URL", frontendService.GetEndpoint("http"))
    .WaitFor(authBackend)
    .WaitFor(frontendService);

builder.Build().Run();
