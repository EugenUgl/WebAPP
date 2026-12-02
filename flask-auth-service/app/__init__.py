import logging
import os
import time
from urllib.parse import quote_plus

from flask import Flask
from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

logger = logging.getLogger(__name__)

db = SQLAlchemy()
login_manager = LoginManager()

DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:postgres@postgres:5432/usersdb"


def _normalize_pg_uri(uri: str) -> str:
    """Приводит схему URI PostgreSQL к драйверу psycopg (v3)."""
    if uri.startswith("postgres://"):
        return "postgresql+psycopg://" + uri[len("postgres://") :]
    if uri.startswith("postgresql://"):
        return "postgresql+psycopg://" + uri[len("postgresql://") :]
    return uri


def _parse_adonet_connection_string(conn_str: str) -> dict[str, str]:
    """Разбирает строку подключения формата ADO.NET (Key=Value;...) без учёта регистра ключей."""
    params: dict[str, str] = {}
    i = 0
    length = len(conn_str)

    while i < length:
        while i < length and conn_str[i] in " \t\r\n;":
            i += 1
        if i >= length:
            break

        eq_pos = conn_str.find("=", i)
        if eq_pos == -1:
            break

        key = conn_str[i:eq_pos].strip().lower()
        i = eq_pos + 1

        while i < length and conn_str[i] in " \t":
            i += 1

        if i < length and conn_str[i] in ('"', "'"):
            quote_char = conn_str[i]
            i += 1
            buf: list[str] = []
            while i < length:
                if conn_str[i] == quote_char:
                    if i + 1 < length and conn_str[i + 1] == quote_char:
                        buf.append(quote_char)
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(conn_str[i])
                i += 1
            value = "".join(buf)
            while i < length and conn_str[i] != ";":
                i += 1
        else:
            semi_pos = conn_str.find(";", i)
            if semi_pos == -1:
                value = conn_str[i:].strip()
                i = length
            else:
                value = conn_str[i:semi_pos].strip()
                i = semi_pos + 1

        if key:
            params[key] = value

    return params


def _build_database_uri() -> str:
    """Формирует SQLALCHEMY_DATABASE_URI по приоритету окружения.

    Приоритет источников:
      1. DATABASE_URL — явный URI (Docker Compose, локальный запуск).
      2. ConnectionStrings__usersdb — строка подключения ADO.NET от .NET Aspire
         через WithReference(usersDb).
      3. Значение по умолчанию для Docker Compose.
    """
    explicit_url = os.environ.get("DATABASE_URL")
    if explicit_url:
        return _normalize_pg_uri(explicit_url.strip())

    aspire_conn = os.environ.get("ConnectionStrings__usersdb")
    if aspire_conn:
        aspire_conn = aspire_conn.strip()
        if "://" in aspire_conn and ";" not in aspire_conn.split("://", 1)[0]:
            return _normalize_pg_uri(aspire_conn)

        params = _parse_adonet_connection_string(aspire_conn)
        host = (
            params.get("host")
            or params.get("server")
            or params.get("data source")
            or "postgres"
        )
        port = params.get("port") or "5432"
        user = (
            params.get("username")
            or params.get("user id")
            or params.get("userid")
            or params.get("uid")
            or params.get("user")
            or "postgres"
        )
        password = params.get("password") or params.get("pwd") or ""
        database = (
            params.get("database")
            or params.get("initial catalog")
            or "usersdb"
        )

        if ":" in host and not host.startswith("["):
            host = f"[{host}]"

        return (
            f"postgresql+psycopg://{quote_plus(user)}:{quote_plus(password)}"
            f"@{host}:{port}/{quote_plus(database)}"
        )

    return DEFAULT_DATABASE_URL


def _migrate_roles_columns(database_uri: str) -> None:
    """Добавляет колонки ролей в уже существующую таблицу пользователей.

    ADD COLUMN IF NOT EXISTS поддерживается только PostgreSQL; для других СУБД
    (например, SQLite в тестах) таблица создаётся сразу с нужными колонками.
    """
    if not database_uri.startswith("postgresql"):
        return
    for column in ("is_owner", "is_admin"):
        db.session.execute(
            text(
                f'ALTER TABLE "user" ADD COLUMN IF NOT EXISTS {column} '
                "BOOLEAN NOT NULL DEFAULT false"
            )
        )
    db.session.commit()


def _ensure_owner() -> None:
    """Назначает владельцем пользователя с наименьшим id, если владельца ещё нет."""
    # Импорт внутри функции, чтобы избежать циклического импорта models -> app
    from .models import User

    if User.query.filter_by(is_owner=True).first() is not None:
        return
    first_user = User.query.order_by(User.id).first()
    if first_user is None:
        return
    first_user.is_owner = True
    first_user.is_admin = True
    db.session.commit()
    logger.info("Пользователь %s назначен владельцем", first_user.username)


def _init_db(app: Flask, retries: int = 10, delay: float = 2.0) -> None:
    """Создаёт таблицы БД с коротким циклом повторных попыток до готовности сервера."""
    database_uri = app.config["SQLALCHEMY_DATABASE_URI"]
    with app.app_context():
        for attempt in range(1, retries + 1):
            try:
                db.create_all()
                _migrate_roles_columns(database_uri)
                _ensure_owner()
                return
            except OperationalError as exc:
                db.session.rollback()
                if attempt == retries:
                    logger.error(
                        "Не удалось инициализировать БД после %d попыток: %s",
                        retries,
                        exc,
                    )
                    raise
                logger.warning(
                    "Сервер БД ещё не готов (попытка %d/%d): %s. Повтор через %.1f с...",
                    attempt,
                    retries,
                    exc,
                    delay,
                )
                time.sleep(delay)


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "super-secret-key-for-sessions"

    database_uri = _build_database_uri()
    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    engine_options: dict = {"pool_pre_ping": True}
    if database_uri.startswith("postgresql"):
        engine_options["connect_args"] = {"connect_timeout": 5}
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"

    # Регистрируем маршруты (Blueprint)
    from .routes import auth as auth_blueprint

    app.register_blueprint(auth_blueprint)

    _init_db(app)

    return app
