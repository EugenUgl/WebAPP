import uuid

from flask_security import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import synonym

db = SQLAlchemy()


def _new_fs_uniquifier() -> str:
    """Новый идентификатор сессии. Существующие строки заполняет миграция авторизации."""
    return uuid.uuid4().hex


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    # Flask-Security читает атрибут password. Это та же колонка password_hash.
    password = synonym("password_hash")
    # Владелец всегда один: первый зарегистрированный пользователь
    is_owner = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    is_admin = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    # Идентификатор сессии Flask-Security (обязательное поле миксина с 4.0.0).
    # В cookie лежит он, а не первичный ключ. Колонку в уже существующую таблицу
    # добавляет сервис авторизации, не этот пакет.
    fs_uniquifier = db.Column(
        db.String(64), unique=True, nullable=False, default=_new_fs_uniquifier
    )

    @property
    def active(self) -> bool:
        """Признак для загрузчика сессии Flask-Security.

        Колонки нет: учётные записи не отключаются, поэтому значение всегда истинно.
        Загрузчик читает ``user.active`` и не пускает пользователя с ложным значением.
        """
        return True
