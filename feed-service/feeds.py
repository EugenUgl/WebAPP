"""Обёртка над ElasticFeeds. Свой движок ленты здесь не реализуется."""

import datetime
import logging
import os
import time
import uuid
from urllib.parse import urlparse

from elasticfeeds.activity import Activity, Actor, Object
from elasticfeeds.aggregators import UnAggregated
from elasticfeeds.exceptions import LinkExistError
from elasticfeeds.manager import Manager

logger = logging.getLogger(__name__)

FEEDS_INDEX = "feeds"
NETWORK_INDEX = "network"


def _connection_settings() -> tuple[str, int, str, str, bool]:
    """Адрес Elasticsearch: строка Aspire или переменные Docker Compose."""
    raw = (
        os.environ.get("ConnectionStrings__elasticsearch")
        or os.environ.get("ES_HOST")
        or "http://elasticsearch:9200"
    ).strip()
    user = os.environ.get("ES_USER", "elastic")
    password = os.environ.get("ES_PASS", "")

    if "://" in raw:
        parsed = urlparse(raw)
        host = parsed.hostname or "elasticsearch"
        port = parsed.port or 9200
        if parsed.username:
            user = parsed.username
        if parsed.password:
            password = parsed.password
        use_ssl = parsed.scheme == "https"
        return host, port, user, password, use_ssl

    port = int(os.environ.get("ES_PORT", "9200"))
    return raw, port, user, password, False


def create_manager(retries: int = 40, delay: float = 5.0) -> Manager:
    """Создаёт Manager, пока Elasticsearch не примет соединение.

    Одна реплика индекса на одиночном узле остаётся неназначенной, поэтому
    число реплик — 0. Это настройка хранилища библиотеки, а не своя лента.
    """
    host, port, user, password, use_ssl = _connection_settings()
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            manager = Manager(
                FEEDS_INDEX,
                NETWORK_INDEX,
                host=host,
                port=port,
                user_name=user,
                user_password=password,
                use_ssl=use_ssl,
                number_of_replicas_in_feeds=0,
                number_of_replicas_in_network=0,
            )
            if manager.create_connection() is None:
                raise ConnectionError("Elasticsearch не ответил на ping")
            return manager
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Elasticsearch ещё не готов (попытка %d/%d): %s",
                attempt,
                retries,
                exc,
            )
            time.sleep(delay)
    raise RuntimeError(f"Не удалось подключиться к Elasticsearch: {last_error}")


def _refresh(manager: Manager) -> None:
    connection = manager.create_connection()
    if connection is None:
        return
    connection.indices.refresh(index=manager.feed_index)
    connection.indices.refresh(index=manager.network_index)


def publish_post(manager: Manager, author_id: str, username: str, text: str) -> str:
    activity = Activity(
        "publish",
        Actor(author_id, "person"),
        Object(str(uuid.uuid4()), "post"),
        extra={"text": text, "username": username},
    )
    activity_id = manager.add_activity_feed(activity)
    _refresh(manager)
    return activity_id


def follow_author(manager: Manager, follower_id: str, author_id: str) -> None:
    # Значение linked по умолчанию вычисляется при импорте библиотеки, а не при вызове.
    # Явная передача текущего времени оставляет в ленте только посты после подписки.
    manager.follow(follower_id, author_id, linked=datetime.datetime.now())
    _refresh(manager)


def unfollow_author(manager: Manager, follower_id: str, author_id: str) -> bool:
    removed = manager.un_follow(follower_id, author_id)
    _refresh(manager)
    return bool(removed)


def home_posts(manager: Manager, author_id: str) -> list[dict]:
    """Посты автора. В метке stable-9.2.1 нет get_activities, поэтому
    используется execute_raw_feeds_query той же библиотеки.
    """
    result = manager.execute_raw_feeds_query(
        {
            "size": 50,
            "query": {
                "bool": {
                    "must": [
                        {"term": {"actor.id": author_id}},
                        {"term": {"type": "publish"}},
                        {"term": {"object.type": "post"}},
                    ]
                }
            },
            "sort": [{"published": {"order": "desc"}}],
        }
    )
    hits = result.get("hits", {}).get("hits", [])
    return [hit["_source"] for hit in hits]


def subscription_posts(manager: Manager, follower_id: str) -> list[dict]:
    """Лента подписок. CursorAggregator в метке stable-9.2.1 нет,
    хронологию отдаёт UnAggregated.
    """
    feeds = manager.get_feeds(UnAggregated(follower_id)) or []
    posts = [
        item
        for item in feeds
        if item.get("type") == "publish"
        and (item.get("object") or {}).get("type") == "post"
    ]
    return posts


def followed_ids(manager: Manager, follower_id: str) -> list[str]:
    links = manager.get_network(follower_id) or []
    ids: list[str] = []
    for link in links:
        if link.get("link_type") != "follow":
            continue
        linked = link.get("linked_activity") or {}
        author_id = linked.get("id")
        if author_id and author_id != follower_id:
            ids.append(str(author_id))
    return ids


__all__ = [
    "LinkExistError",
    "create_manager",
    "publish_post",
    "follow_author",
    "unfollow_author",
    "home_posts",
    "subscription_posts",
    "followed_ids",
]
