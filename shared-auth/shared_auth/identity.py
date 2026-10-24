"""Инициализация Flask-Security и вход пользователя в сессию.

Модуль скрывает две неочевидные особенности библиотеки, из-за которых сервисы
идентичности легко настроить несовместимо друг с другом.
"""

from flask import redirect, url_for
from flask_security import Security, SQLAlchemyUserDatastore, current_user, login_user

from .models import define_models

#: Ключ, под которым датастор доступен в ``app.extensions``.
_DATASTORE_KEY = "identity_datastore"


def init_identity(app, db, register_blueprint=True, unauth_endpoint="auth.login"):
    """Подключить Flask-Security к приложению.

    :param register_blueprint: регистрировать ли стандартные страницы входа,
        регистрации и выхода Flask-Security. Сервису, у которого есть свои
        страницы с такими же адресами, следует передать ``False``.
    :param unauth_endpoint: endpoint страницы входа сервиса. Применяется только
        при ``register_blueprint=False``: в этом режиме стандартный обработчик
        неаутентифицированного доступа не может построить ссылку на
        ``security.login`` (такого маршрута нет) и падает с ``BuildError``.
    """
    User, Role = define_models(db)
    user_datastore = SQLAlchemyUserDatastore(db, User, Role)
    security = Security(app, user_datastore, register_blueprint=register_blueprint)

    if not register_blueprint:
        security._unauthn_handler = lambda mechanisms=None, headers=None: redirect(
            url_for(unauth_endpoint)
        )

    app.extensions[_DATASTORE_KEY] = user_datastore
    return security, user_datastore


def get_datastore():
    """Вернуть датастор Flask-Security текущего приложения.

    Создавать пользователя нужно именно через датастор: только он проставляет
    обязательные поля ``active`` и ``fs_uniquifier`` (последнее потом попадает
    в сессию и по нему пользователя находит сервис личного кабинета).
    """
    from flask import current_app

    return current_app.extensions[_DATASTORE_KEY]


def login_and_commit(db, user, authn_via=None):
    """Войти в сессию и зафиксировать изменения пользователя.

    ``flask_security.login_user`` может изменить запись (поля последнего входа),
    но не делает commit: это ответственность вызывающего кода.
    """
    login_user(user, authn_via=authn_via)
    db.session.commit()


def create_user(datastore, username, email, password):
    """Создать пользователя с корректно захешированным паролем.

    Обёртка обязательна: ``datastore.create_user`` сохраняет пароль **как есть**
    и не сообщает об ошибке, если ему передали открытый текст. Здесь пароль
    всегда хешируется через Flask-Security, поэтому формат совпадает у всех
    сервисов.
    """
    from flask_security import hash_password

    return datastore.create_user(username=username, email=email, password=hash_password(password))


def get_current_user():
    """Вернуть текущего пользователя.

    Обёртка нужна, чтобы сервисы не обращались к ``flask_login.current_user``:
    Flask-Security хранит в сессии идентификатор ``fs_uniquifier``, и только её
    собственный ``current_user`` умеет его разрешать.
    """
    return current_user


__all__ = [
    "create_user",
    "get_current_user",
    "get_datastore",
    "init_identity",
    "login_and_commit",
]
