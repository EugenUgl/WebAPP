import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Каталог сервиса содержит дефис ("flask-auth-service"), поэтому его нельзя
# импортировать обычным способом. Загружаем модули вручную под псевдонимом.
ROOT = Path(__file__).resolve().parents[2]
AUTH_APP_DIR = ROOT / "flask-auth-service" / "app"
SHARED_AUTH_DIR = ROOT / "shared-auth"
PKG = "flask_auth_service"


def _load(fullname: str, path: Path):
    spec = importlib.util.spec_from_file_location(fullname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[fullname] = mod
    spec.loader.exec_module(mod)
    return mod


# Общий пакет сервисов идентичности импортируется обычным способом:
# в имени каталога нет дефиса.
if str(SHARED_AUTH_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_AUTH_DIR))


def _load_auth_package():
    """Загрузить пакет auth-сервиса один раз на процесс."""
    pkg = _load(PKG, AUTH_APP_DIR / "__init__.py")
    pkg.__path__ = [str(AUTH_APP_DIR)]
    _load(f"{PKG}.models", AUTH_APP_DIR / "models.py")
    _load(f"{PKG}.events", AUTH_APP_DIR / "events.py")
    _load(f"{PKG}.routes", AUTH_APP_DIR / "routes.py")
    return pkg


if PKG not in sys.modules:
    _load_auth_package()


@pytest.fixture()
def app(tmp_path, monkeypatch):
    # Изолированная тестовая БД в tmp_path. SECRET_KEY и соль подписи пароля
    # задаются явно: они обязаны совпадать у всех сервисов идентичности.
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    monkeypatch.setenv("SECURITY_PASSWORD_SALT", "test-password-salt")
    from flask_auth_service import create_app

    application = create_app()
    application.config["TESTING"] = True
    application.config["WTF_CSRF_ENABLED"] = False
    yield application


@pytest.fixture()
def client(app):
    # Публикацию события в NATS мокаем глобально: юнит-тесты не должны
    # подключаться к реальному брокеру. Отдельные тесты могут переопределять
    # поведение через @patch на конкретный вызов.
    with patch("flask_auth_service.routes.publish_user_registered") as mock_publish:
        with app.test_client() as c:
            c.mock_publish = mock_publish
            yield c
