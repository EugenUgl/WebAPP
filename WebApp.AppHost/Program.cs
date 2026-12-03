using Aspire.Hosting;

// Точка входа .NET Aspire AppHost: описывает систему из Python-сервисов
// в контейнерах, СУБД PostgreSQL, Elasticsearch и брокера NATS JetStream.
//
// Запуск:  dotnet run --project WebApp.AppHost
// Панель:  https://localhost:17101 (профиль https) или http://localhost:15101 (профиль http)
//
// Образы собираются из Dockerfile сервисов. Переменная PORT не задаётся:
// процессы слушают порты по умолчанию (5000 и 80), совпадающие с targetPort.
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
var booksDb = postgres.AddDatabase("booksdb");

// --- Хранилище ленты --------------------------------------------------------
// Пакета Aspire.Hosting.Elasticsearch 17.0.0 на NuGet нет (ближайшая ветка — 13.x),
// поэтому Elasticsearch 9.2.1 поднимается обычным контейнером. Пароль тот же,
// что и в Docker Compose, чтобы оба способа запуска смотрели в один контракт.
var elasticsearchPassword = builder.AddParameter("elasticsearch-password", "elasticdev");
var elasticsearch = builder.AddContainer(
        "elasticsearch",
        "docker.elastic.co/elasticsearch/elasticsearch",
        "9.2.1")
    .WithHttpEndpoint(targetPort: 9200, name: "http")
    .WithEnvironment("discovery.type", "single-node")
    .WithEnvironment("xpack.security.enabled", "true")
    .WithEnvironment("xpack.security.http.ssl.enabled", "false")
    .WithEnvironment("ELASTIC_PASSWORD", elasticsearchPassword)
    .WithEnvironment("ES_JAVA_OPTS", "-Xms512m -Xmx512m")
    .WithEnvironment("ingest.geoip.downloader.enabled", "false")
    .WithVolume("webapp-elasticsearch-data", "/usr/share/elasticsearch/data");

// --- Auth Backend -----------------------------------------------------------
// Flask-приложение. WithReference передаёт строки подключения в
// ConnectionStrings__usersdb и ConnectionStrings__nats.
var authBackend = builder.AddDockerfile(
        "flask-auth-service",
        "..",
        "flask-auth-service/Dockerfile")
    .WithHttpEndpoint(port: 5101, targetPort: 5000)
    .WithReference(usersDb)
    .WaitFor(usersDb)
    .WithReference(nats)
    .WaitFor(nats)
    .WithEnvironment("SECRET_KEY", "super-secret-key-for-sessions")
    .WithEnvironment("SECURITY_PASSWORD_SALT", "super-secret-password-salt");

// --- Frontend Service -------------------------------------------------------
// Отдаёт лендинг и слушает поток событий user.registered из JetStream.
var frontendService = builder.AddDockerfile("frontend-service", "../frontend-service")
    .WithHttpEndpoint(port: 5102, targetPort: 5000)
    .WithReference(nats)
    .WaitFor(nats);

// --- Сервис ленты -----------------------------------------------------------
var feedService = builder.AddDockerfile("feed-service", "../feed-service")
    .WithHttpEndpoint(port: 5103, targetPort: 5000)
    .WithEnvironment("AUTH_SERVICE_URL", authBackend.GetEndpoint("http"))
    .WithEnvironment("ES_HOST", elasticsearch.GetEndpoint("http"))
    .WithEnvironment("ES_USER", "elastic")
    .WithEnvironment("ES_PASS", elasticsearchPassword)
    .WaitFor(elasticsearch)
    .WaitFor(authBackend);

// --- Личный кабинет ---------------------------------------------------------
// Та же база usersdb и те же секреты сессии, что у авторизации.
// Схему не мигрирует: стартует после auth, когда таблицы уже есть.
var profileService = builder.AddDockerfile(
        "user-profile-service",
        "..",
        "user-profile-service/Dockerfile")
    .WithHttpEndpoint(port: 5104, targetPort: 5000)
    .WithReference(usersDb)
    .WaitFor(authBackend)
    .WithEnvironment("SECRET_KEY", "super-secret-key-for-sessions")
    .WithEnvironment("SECURITY_PASSWORD_SALT", "super-secret-password-salt")
    .WithEnvironment("FEED_SERVICE_URL", feedService.GetEndpoint("http"));

// --- Сервис книг ------------------------------------------------------------
// PORT не задаётся: процесс слушает 5000, как targetPort.
// WithReference кладёт строку в ConnectionStrings__booksdb.
var booksService = builder.AddDockerfile("books-service", "../books-service")
    .WithHttpEndpoint(port: 5105, targetPort: 5000)
    .WithReference(booksDb)
    .WaitFor(booksDb)
    .WaitFor(authBackend)
    .WithEnvironment("AUTH_SERVICE_URL", authBackend.GetEndpoint("http"))
    .WithEnvironment("FEED_SERVICE_URL", feedService.GetEndpoint("http"))
    .WithEnvironment("BOOKS_DIR", "/data/books")
    .WithVolume("webapp-books-data", "/data/books");

// Формы на домашней ленте запрашивают список книг у этого сервиса.
feedService.WithEnvironment("BOOKS_SERVICE_URL", booksService.GetEndpoint("http"));

// --- API Gateway ------------------------------------------------------------
// Единственная внешняя точка входа. GetEndpoint("http") для контейнера-потребителя
// разрешается во внутренний адрес сети контейнеров.
builder.AddDockerfile("gateway", "../gateway")
    .WithHttpEndpoint(port: 8080, targetPort: 80)
    .WithEnvironment("AUTH_SERVICE_URL", authBackend.GetEndpoint("http"))
    .WithEnvironment("FRONTEND_SERVICE_URL", frontendService.GetEndpoint("http"))
    .WithEnvironment("FEED_SERVICE_URL", feedService.GetEndpoint("http"))
    .WithEnvironment("PROFILE_SERVICE_URL", profileService.GetEndpoint("http"))
    .WithEnvironment("BOOKS_SERVICE_URL", booksService.GetEndpoint("http"))
    .WaitFor(authBackend)
    .WaitFor(frontendService)
    .WaitFor(feedService)
    .WaitFor(profileService)
    .WaitFor(booksService);

builder.Build().Run();
