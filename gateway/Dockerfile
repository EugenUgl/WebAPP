# --- API Gateway ---
# Лёгкий образ Python, версия зафиксирована для воспроизводимой сборки
FROM python:3.11.9-slim

# Переменные окружения Python: без .pyc, небуферизованный вывод (важно для логов)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Слой зависимостей отдельно от кода — использует кеш Docker-слоёв при пересборке
COPY requirements.txt .
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host pypi.pythonhosted.org --trusted-host files.pythonhosted.org -r requirements.txt

# Сначала зависимости, затем исходный код
COPY gateway.py .

# Шлюз слушает порт 80 внутри контейнера
EXPOSE 80

# Проверка живости: шлюз должен отвечать 502 без бэкендов, но процесс должен быть жив
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 80), 2)" || exit 1

CMD ["python", "gateway.py"]
