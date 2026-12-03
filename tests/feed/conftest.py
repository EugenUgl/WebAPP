"""Лента без Elasticsearch.

При импорте app.py вызывает create_manager(), а тот сразу соединяется
с Elasticsearch. Пакет elasticfeeds здесь не нужен: его модули подменены
до импорта, настоящая publish_post собирает extra, менеджер только
запоминает активность.
"""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

SERVICE_DIR = Path(__file__).resolve().parents[2] / "feed-service"


class Actor:
    def __init__(self, actor_id, actor_type):
        self.id = actor_id
        self.type = actor_type


class Object:
    def __init__(self, object_id, object_type):
        self.id = object_id
        self.type = object_type


class Activity:
    def __init__(self, verb, actor, obj, extra=None, **kwargs):
        self.verb = verb
        self.actor = actor
        self.object = obj
        self.extra = extra or {}


class LinkExistError(Exception):
    pass


class UnAggregated:
    pass


class _Indices:
    def refresh(self, index=None):
        return None


class _Connection:
    def __init__(self):
        self.indices = _Indices()


class Manager:
    """Граница вместо Elasticsearch: активности остаются в памяти процесса."""

    def __init__(self, *args, **kwargs):
        self.feed_index = args[0] if args else "feeds"
        self.network_index = args[1] if len(args) > 1 else "network"
        self.max_link_size = 50
        self.activities = []

    def create_connection(self):
        return _Connection()

    def add_activity_feed(self, activity):
        self.activities.append(activity)
        return f"activity-{len(self.activities)}"

    def execute_raw_feeds_query(self, query):
        hits = []
        for activity in self.activities:
            hits.append(
                {
                    "_source": {
                        "published": "2026-12-03T00:00:00",
                        "type": activity.verb,
                        "actor": {"id": activity.actor.id, "type": activity.actor.type},
                        "object": {"id": activity.object.id, "type": activity.object.type},
                        "extra": activity.extra,
                    }
                }
            )
        return {"hits": {"hits": hits}}

    def execute_raw_network_query(self, query):
        return {"hits": {"hits": []}}

    def get_network(self, follower_id):
        return []

    def get_feeds(self, aggregator):
        return []


def _install_elasticfeeds_stub():
    package = types.ModuleType("elasticfeeds")
    package.__path__ = []
    package.__package__ = "elasticfeeds"

    activity = types.ModuleType("elasticfeeds.activity")
    activity.Activity = Activity
    activity.Actor = Actor
    activity.Object = Object

    aggregators = types.ModuleType("elasticfeeds.aggregators")
    aggregators.UnAggregated = UnAggregated

    exceptions = types.ModuleType("elasticfeeds.exceptions")
    exceptions.LinkExistError = LinkExistError

    manager = types.ModuleType("elasticfeeds.manager")
    manager.Manager = Manager

    package.activity = activity
    package.aggregators = aggregators
    package.exceptions = exceptions
    package.manager = manager

    sys.modules["elasticfeeds"] = package
    sys.modules["elasticfeeds.activity"] = activity
    sys.modules["elasticfeeds.aggregators"] = aggregators
    sys.modules["elasticfeeds.exceptions"] = exceptions
    sys.modules["elasticfeeds.manager"] = manager


def _load_feed_app():
    _install_elasticfeeds_stub()
    service = str(SERVICE_DIR)
    if service not in sys.path:
        sys.path.insert(0, service)
    spec = importlib.util.spec_from_file_location("feed_service_app", SERVICE_DIR / "app.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["feed_service_app"] = module
    spec.loader.exec_module(module)
    sys.path.remove(service)
    return module


feed_app = _load_feed_app()


@pytest.fixture
def client():
    feed_app.manager.activities.clear()
    feed_app.app.config["TESTING"] = True
    with feed_app.app.test_client() as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def mock_internal_me(monkeypatch):
    """Кто вошёл, лента узнаёт по GET /internal/me. Без cookie сессии — 401."""
    calls = []

    def fake_get(url, cookies=None, timeout=None, params=None, **kwargs):
        has_session = bool(cookies and cookies.get("session"))
        calls.append({"url": url, "has_session": has_session})
        response = _Response(200 if has_session else 401, {"id": "7", "username": "reader"})
        if not has_session:
            response = _Response(401, {"error": "unauthorized"})
        return response

    monkeypatch.setattr(feed_app.requests, "get", fake_get)
    return calls


class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload
