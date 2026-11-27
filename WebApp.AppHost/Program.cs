using Aspire.Hosting;

// Точка входа .NET Aspire AppHost: описывает всю систему из трёх Python-сервисов
// и брокера NATS JetStream.
//
// Запуск:  dotnet run --project WebApp.AppHost
// Панель:  https://localhost:17001 (профиль https) или http://localhost:15001 (профиль http)
//
// Требование к машине: установленный Python 3.11+ и созданные виртуальные
// окружения .venv в каждом сервисе. Абсолютные пути подставляются от
// расположения AppHost, поэтому проект переносим между машинами.
var builder = DistributedApplication.CreateBuilder(args);

// Корень репозитория (на уровень выше каталога AppHost).
var repoRoot = Path.GetFullPath(Path.Combine(builder.AppHostDirectory, ".."));

// Путь к интерпретатору конкретного сервиса внутри его .venv.
// Важно: передаём АБСОЛЮТНЫЙ путь. AddPythonApp ищет `python` в PATH,
// и на Windows находит заглушку Microsoft Store, из-за чего процесс не стартует.
string VenvPython(string serviceDir) => Path.Combine(repoRoot, serviceDir, ".venv", "Scripts", "python.exe");

// --- Брокер сообщений -------------------------------------------------------
// Aspire поднимает официальный образ NATS с JetStream.
// WithDataVolume сохраняет стримы и сообщения между перезапусками.
var nats = builder.AddNats("nats")
    .WithJetStream()
    .WithDataVolume();

// --- Предупреждение о недостающих окружениях --------------------------------
var missingVenvs = new[] { "flask-auth-service", "frontend-service", "gateway" }
    .Where(d => !File.Exists(VenvPython(d)))
    .ToArray();

if (missingVenvs.Length > 0)
{
    builder.Eventing.Subscribe<BeforeStartEvent>((_, _) =>
    {
        Console.WriteLine();
        Console.WriteLine("========================================================");
        Console.WriteLine(" Не найдены виртуальные окружения Python (.venv):");
        foreach (var d in missingVenvs)
        {
            Console.WriteLine($"   - {d}");
        }
        Console.WriteLine();
        Console.WriteLine(" Создайте их до запуска AppHost:");
        Console.WriteLine("   python -m venv flask-auth-service/.venv");
        Console.WriteLine("   python -m venv frontend-service/.venv");
        Console.WriteLine("   python -m venv gateway/.venv");
        Console.WriteLine("========================================================");
        Console.WriteLine();
        return Task.CompletedTask;
    });
}

// --- Auth Backend -----------------------------------------------------------
// Flask-приложение (run.py).
// WithReference(nats) кладёт готовую строку подключения с логином и паролем
// в переменную ConnectionStrings__nats — её читает app/events.py.
var authBackend = builder.AddExecutable(
        "auth-backend",
        VenvPython("flask-auth-service"),
        Path.Combine(repoRoot, "flask-auth-service"),
        "run.py")
    .WithHttpEndpoint(port: 5101, env: "PORT")
    .WithReference(nats)
    .WaitFor(nats);

// --- Frontend Service -------------------------------------------------------
// Отдаёт лендинг и слушает поток событий user.registered из JetStream.
var frontendService = builder.AddExecutable(
        "frontend-service",
        VenvPython("frontend-service"),
        Path.Combine(repoRoot, "frontend-service"),
        "app.py")
    .WithHttpEndpoint(port: 5102, env: "PORT")
    .WithReference(nats)
    .WaitFor(nats);

// --- API Gateway ------------------------------------------------------------
// Единственная внешняя точка входа. Адреса внутренних сервисов Aspire
// передаёт через переменные окружения, которые читает gateway.py.
var gateway = builder.AddExecutable(
        "gateway",
        VenvPython("gateway"),
        Path.Combine(repoRoot, "gateway"),
        "gateway.py")
    .WithHttpEndpoint(port: 8080, env: "PORT")
    .WithEnvironment("AUTH_SERVICE_URL", authBackend.GetEndpoint("http"))
    .WithEnvironment("FRONTEND_SERVICE_URL", frontendService.GetEndpoint("http"))
    .WaitFor(authBackend)
    .WaitFor(frontendService);

builder.Build().Run();
