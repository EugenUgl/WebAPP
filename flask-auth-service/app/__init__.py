import os

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from shared_auth import apply_identity_config, init_identity

db = SQLAlchemy()


def create_app():
    app = Flask(__name__)
    apply_identity_config(
        app,
        secret_key=os.environ.get("SECRET_KEY", "dev-secret-key-change-me"),
        password_salt=os.environ.get("SECURITY_PASSWORD_SALT", "dev-password-salt-change-me"),
        # В тестах задаётся через DATABASE_URL (например, sqlite:////tmp/test.db).
        database_uri=os.environ.get("DATABASE_URL", "sqlite:////data/app.db"),
        extra={
            # Вход и регистрация реализованы своими маршрутами, поэтому
            # стандартные страницы Flask-Security не регистрируются.
            "SECURITY_REGISTERABLE": False,
            "SECURITY_CHANGEABLE": False,
        },
    )
    db.init_app(app)
    init_identity(app, db, register_blueprint=False)

    from .routes import auth as auth_blueprint

    app.register_blueprint(auth_blueprint)

    with app.app_context():
        db.create_all()

    return app
