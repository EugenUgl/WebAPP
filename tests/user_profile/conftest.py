import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Каталоги сервисов содержат дефис ("user-profile-service", "flask-auth-service"),
# поэтому их нельзя импортировать обычным способом. Загружаем модули вручную.
ROOT = Path(__file__).resolve().parents[2]
SHARED_AUTH_DIR = ROOT / "shared-auth"

PROFILE_APP_DIR = ROOT / "user-profile-service" / "app"
PROFILE_PKG = "user_profile_service"

AUTH_APP_DIR = ROOT / "flask-auth-service" / "app"
AUTH_PKG = "flask_auth_service"


def _load(fullname: str, path: Path):
    spec = importlib.util.spec_from_file_location(fullname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[fullname] = mod
    spec.loader.exec_module(mod)
    return mod


# Общий пакет сервисов идентичности импортируется обычным способом.
if str(SHARED_AUTH_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_AUTH_DIR))


def _load_service(pkg: str, app_dir: Path):
    """Загрузить пакет сервиса (__init__.py + модули) под псевдонимом."""
    package = _load(pkg, app_dir / "__init__.py")
    package.__path__ = [str(app_dir)]
    _load(f"{pkg}.models", app_dir / "models.py")
    _load(f"{pkg}.events", app_dir / "events.py")
    _load(f"{pkg}.routes", app_dir / "routes.py")
    return package


if PROFILE_PKG not in sys.modules:
    _load_service(PROFILE_PKG, PROFILE_APP_DIR)


def load_auth_service():
    """Пакет auth-бэкенда (нужен только сквозным тестам)."""
    if AUTH_PKG not in sys.modules:
        _load_service(AUTH_PKG, AUTH_APP_DIR)
    return sys.modules[AUTH_PKG]


def make_auth_client():
    """Готовый test-client auth-бэкенда с замоканной публикацией в NATS."""
    auth = load_auth_service()
    auth_app = auth.create_app()
    auth_app.config["TESTING"] = True
    auth_app.config["WTF_CSRF_ENABLED"] = False
    # NATS в этих тестах не участвует.
    sys.modules[f"{AUTH_PKG}.routes"].publish_user_registered = lambda _username: None
    return auth_app, auth_app.test_client()


def session_cookie_for(app, user_id):
    """Собрать cookie сессии для пользователя.

    Используется тот же механизм Flask-Security, что и при входе через
    auth-бэкенд, поэтому подмена не влияет на проверяемое поведение.
    """
    from flask import session
    from flask_security import login_user
    from user_profile_service import db
    from user_profile_service.models import User

    with app.test_request_context():
        record = db.session.get(User, user_id)
        login_user(record)
        session_data = dict(session)

    return app.session_interface.get_signing_serializer(app).dumps(session_data)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Общие переменные окружения: соль и ключ обязаны совпадать у сервисов."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'profile.db'}")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("SECURITY_PASSWORD_SALT", "test-password-salt")
    return monkeypatch


@pytest.fixture()
def app(env):
    from user_profile_service import create_app

    application = create_app()
    application.config["TESTING"] = True
    application.config["WTF_CSRF_ENABLED"] = False
    yield application


@pytest.fixture()
def client(app):
    # Публикацию события в NATS мокаем глобально: юнит-тесты не должны
    # подключаться к реальному брокеру.
    with patch("user_profile_service.routes.publish_profile_updated") as mock_publish:
        with app.test_client() as c:
            c.mock_publish = mock_publish
            yield c


@pytest.fixture()
def user(app):
    """????????????, ????????? ??? ??, ??? ??? ?????? auth-??????.

    ?????? ????????? ????? ???????? Flask-Security: ?????? ?? ???????????
    ???????????? `active` ? `fs_uniquifier`, ? ??????? `create_user` ???????? ??????.
    """
    from shared_auth import create_user, get_datastore

    with app.app_context():
        created = create_user(
            get_datastore(),
            username="zoe",
            email="zoe@example.com",
            password="password123",
        )
        get_datastore().commit()
        return created.id


@pytest.fixture()
def logged_in_client(app, client, user):
    """Клиент с валидной сессией."""
    cookie = session_cookie_for(app, user)
    client.set_cookie("session", cookie)
    return client
