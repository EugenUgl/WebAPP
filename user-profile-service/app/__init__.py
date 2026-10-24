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
        # Та же база, что и у auth-backend: пользователи и сессии должны быть общими.
        database_uri=os.environ.get("DATABASE_URL", "sqlite:////data/app.db"),
        extra={
            "SECURITY_URL_PREFIX": "/user",
            # Здесь используются стандартные страницы Flask-Security: смена
            # пароля и выход. Регистрацией и входом владеет auth-backend.
            "SECURITY_REGISTERABLE": False,
            "SECURITY_RECOVERABLE": False,
            "SECURITY_CHANGEABLE": True,
            "SECURITY_LOGOUT_METHODS": ["GET", "POST"],
            "SECURITY_POST_LOGIN_VIEW": "/user/profile",
            "SECURITY_POST_CHANGE_VIEW": "/user/profile",
        },
    )
    db.init_app(app)
    init_identity(app, db, register_blueprint=True)

    from .routes import profile as profile_blueprint

    app.register_blueprint(profile_blueprint)

    with app.app_context():
        db.create_all()

    return app
