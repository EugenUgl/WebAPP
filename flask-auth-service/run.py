import os

from app import create_app

app = create_app()

if __name__ == '__main__':
    # В контейнере обязательно слушаем 0.0.0.0, чтобы сервер принимал внешние запросы.
    # Порт берём из окружения: в Docker Compose по умолчанию 5000,
    # в .NET Aspire AppHost передаёт свободный порт через переменную PORT.
    port = int(os.environ.get("PORT", "5000"))
    app.run(host='0.0.0.0', port=port)
