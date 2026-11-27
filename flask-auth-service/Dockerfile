# --- Auth Backend Service ---
FROM python:3.11.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Слой зависимостей отдельно от кода — кешируется между сборками
COPY requirements.txt .
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host pypi.pythonhosted.org --trusted-host files.pythonhosted.org -r requirements.txt

# Код приложения
COPY . .

EXPOSE 5000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 5000), 2)" || exit 1

CMD ["python", "run.py"]
