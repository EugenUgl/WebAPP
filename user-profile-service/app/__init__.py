from flask import Flask

from shared_auth import init_security


def create_app():
    """Кабинет читает ту же сессию и ту же базу. Схему не создаёт и не мигрирует."""
    app = Flask(__name__)
    init_security(app)

    from .routes import profile as profile_blueprint

    app.register_blueprint(profile_blueprint)
    return app
