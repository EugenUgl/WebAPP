import logging
import time
import uuid

from flask import Flask
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from shared_auth import User, db, init_security

logger = logging.getLogger(__name__)


def _migrate_roles_columns(database_uri: str) -> None:
    """Добавляет колонки ролей в уже существующую таблицу пользователей.

    ADD COLUMN IF NOT EXISTS поддерживается только PostgreSQL; для других СУБД
    таблица создаётся сразу с нужными колонками.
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


def _migrate_fs_uniquifier(database_uri: str) -> None:
    """Добавляет идентификатор сессии Flask-Security в уже существующую таблицу.

    Новая база получает колонку через create_all. Здесь только старые таблицы,
    созданные до появления fs_uniquifier.
    """
    if not database_uri.startswith("postgresql"):
        return
    columns = {col["name"] for col in inspect(db.engine).get_columns("user")}
    if "fs_uniquifier" in columns:
        return
    db.session.execute(text('ALTER TABLE "user" ADD COLUMN fs_uniquifier VARCHAR(64)'))
    db.session.commit()
    rows = db.session.execute(text('SELECT id FROM "user" WHERE fs_uniquifier IS NULL')).all()
    for (user_id,) in rows:
        db.session.execute(
            text('UPDATE "user" SET fs_uniquifier = :value WHERE id = :id'),
            {"value": uuid.uuid4().hex, "id": user_id},
        )
    db.session.execute(text('ALTER TABLE "user" ALTER COLUMN fs_uniquifier SET NOT NULL'))
    db.session.execute(
        text(
            'CREATE UNIQUE INDEX IF NOT EXISTS uq_user_fs_uniquifier '
            'ON "user" (fs_uniquifier)'
        )
    )
    db.session.commit()


def _ensure_owner() -> None:
    """Назначает владельцем пользователя с наименьшим id, если владельца ещё нет."""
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
                _migrate_fs_uniquifier(database_uri)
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
    init_security(app)

    from .routes import auth as auth_blueprint

    app.register_blueprint(auth_blueprint)
    _init_db(app)
    return app
