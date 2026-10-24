"""Единая конфигурация подсистемы идентичности.

Значения, от которых зависит совместимость сессий и хешей паролей между
сервисами, заданы в одном месте, чтобы окружения сервисов не разъезжались.
"""

#: Атрибуты, по которым разрешён вход. По умолчанию Flask-Security умеет искать
#: пользователя только по email, поэтому username добавлен явно.
USER_IDENTITY_ATTRIBUTES = [
    {"email": {"case_insensitive": True}},
    {"username": {"case_insensitive": True}},
]

#: Минимальная длина пароля (проверяется на регистрации и смене пароля).
PASSWORD_MIN_LENGTH = 8

#: Общие настройки Flask-Security, которые должны совпадать у всех сервисов,
#: использующих сессию: имя cookie, срок жизни, отсутствие писем без SMTP.
IDENTITY_CONFIG = {
    "SECURITY_USER_IDENTITY_ATTRIBUTES": USER_IDENTITY_ATTRIBUTES,
    "SECURITY_PASSWORD_LENGTH_MIN": PASSWORD_MIN_LENGTH,
    # Письма в этом окружении не отправляются: почтовый бэкенд не подключён.
    "SECURITY_SEND_REGISTER_EMAIL": False,
    "SECURITY_SEND_PASSWORD_CHANGE_EMAIL": False,
    "SECURITY_SEND_PASSWORD_RESET_EMAIL": False,
    "SECURITY_SEND_PASSWORD_RESET_NOTICE_EMAIL": False,
    "SESSION_COOKIE_NAME": "session",
}


def apply_identity_config(app, secret_key, password_salt, database_uri, extra=None):
    """Записать в конфигурацию приложения общие и сервис-специфичные значения."""
    app.config["SECRET_KEY"] = secret_key
    app.config["SECURITY_PASSWORD_SALT"] = password_salt
    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    # Две реплики сервиса могут обращаться к одному SQLite-файлу.
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"connect_args": {"check_same_thread": False}}
    app.config.update(IDENTITY_CONFIG)
    if extra:
        app.config.update(extra)
    return app
