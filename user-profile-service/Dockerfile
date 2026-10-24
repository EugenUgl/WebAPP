# 1. Используем официальный легкий образ Python
FROM python:3.11-slim

# 2. Устанавливаем рабочую директорию внутри контейнера
WORKDIR /app

# 3. Копируем общий пакет сервисов идентичности и устанавливаем зависимости.
#    Контекст сборки — корень репозитория, поэтому путь указывается относительно него.
COPY shared-auth/ /shared-auth/
COPY user-profile-service/requirements.txt .
RUN pip install --no-cache-dir --trusted-host pypi.org --trusted-host pypi.pythonhosted.org --trusted-host files.pythonhosted.org /shared-auth -r requirements.txt

# 4. Копируем весь остальной код сервиса в контейнер
COPY user-profile-service/ .

# 5. Открываем порт 5000 для внешнего мира
EXPOSE 5000

# 6. Команда для запуска приложения
CMD ["python", "run.py"]