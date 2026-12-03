# --- User Profile Service ---
# Контекст сборки — корень репозитория: в образ нужен и shared-auth.
FROM python:3.11.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY shared-auth /tmp/shared-auth
COPY user-profile-service/requirements.txt .
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host pypi.pythonhosted.org --trusted-host files.pythonhosted.org /tmp/shared-auth -r requirements.txt

COPY user-profile-service/ .

EXPOSE 5000

HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 5000), 2)" || exit 1

CMD ["python", "run.py"]
