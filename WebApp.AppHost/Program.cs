using Aspire.Hosting;

// Точка входа .NET Aspire AppHost: описывает систему из трёх Python-сервисов
// в контейнерах, СУБД PostgreSQL и брокера NATS JetStream.
//
// Запуск:  dotnet run --project WebApp.AppHost
// Панель:  https://localhost:17101 (профиль https) или http://localhost:15101 (профиль http)
//
// Образы собираются из Dockerfile сервисов. Переменная PORT не задаётся:
// процессы слушают порты по умолчанию (5000, 5000 и 80), совпадающие с targetPort.
var builder = DistributedApplication.CreateBuilder(args);

// --- Брокер сообщений -------------------------------------------------------
// Aspire поднимает официальный образ NATS с JetStream.
// WithDataVolume сохраняет стримы и сообщения между перезапусками.
var nats = builder.AddNats("nats")
    .WithJetStream()
    .WithDataVolume();

// --- База данных авторизации ------------------------------------------------
// Aspire поднимает контейнер PostgreSQL с постоянным томом данных и базой usersdb.
var postgres = builder.AddPostgres("postgres")
    .WithDataVolume();
var usersDb = postgres.AddDatabase("usersdb");

// --- Auth Backend -----------------------------------------------------------
// Flask-приложение. WithReference передаёт строки подключения в
// ConnectionStrings__usersdb и ConnectionStrings__nats.
var authBackend = builder.AddDockerfile("flask-auth-service", "../flask-auth-service")
    .WithHttpEndpoint(port: 5101, targetPort: 5000)
    .WithReference(usersDb)
    .WaitFor(usersDb)
    .WithReference(nats)
    .WaitFor(nats);

// --- Frontend Service -------------------------------------------------------
// Отдаёт лендинг и слушает поток событий user.registered из JetStream.
var frontendService = builder.AddDockerfile("frontend-service", "../frontend-service")
    .WithHttpEndpoint(port: 5102, targetPort: 5000)
    .WithReference(nats)
    .WaitFor(nats);

// --- API Gateway ------------------------------------------------------------
// Единственная внешняя точка входа. GetEndpoint("http") для контейнера-потребителя
// разрешается во внутренний адрес сети контейнеров.
builder.AddDockerfile("gateway", "../gateway")
    .WithHttpEndpoint(port: 8080, targetPort: 80)
    .WithEnvironment("AUTH_SERVICE_URL", authBackend.GetEndpoint("http"))
    .WithEnvironment("FRONTEND_SERVICE_URL", frontendService.GetEndpoint("http"))
    .WaitFor(authBackend)
    .WaitFor(frontendService);

builder.Build().Run();
