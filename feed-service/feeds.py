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


def _filled(value: str | None) -> str | None:
    """Непустая строка без крайних пробелов, иначе None."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def publish_post(
    manager: Manager,
    author_id: str,
    username: str,
    text: str,
    *,
    book_id: str | None = None,
    book_title: str | None = None,
    chapter_href: str | None = None,
    chapter_title: str | None = None,
) -> str:
    """Пост в ленту. Обычный текст оставляет в extra только text и username.

    Книжный пост добавляет book_id и, если переданы, book_title, а для главы
    ещё chapter_href и chapter_title. Форма активности прежняя: глагол publish,
    действующее лицо person, объект post.
    """
    extra: dict[str, str] = {"text": text, "username": username}
    stored_book_id = _filled(book_id)
    if stored_book_id:
        extra["book_id"] = stored_book_id
        stored_title = _filled(book_title)
        if stored_title:
            extra["book_title"] = stored_title
        stored_href = _filled(chapter_href)
        if stored_href:
            extra["chapter_href"] = stored_href
        stored_chapter = _filled(chapter_title)
        if stored_chapter:
            extra["chapter_title"] = stored_chapter
    activity = Activity(
        "publish",
        Actor(author_id, "person"),
        Object(str(uuid.uuid4()), "post"),
        extra=extra,
    )
    activity_id = manager.add_activity_feed(activity)
    _refresh(manager)
    return activity_id


def follow_author(manager: Manager, follower_id: str, author_id: str) -> None:
    # Значение linked по умолчанию вычисляется при импорте библиотеки, а не при вызове.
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


class AllHistoryAggregator(UnAggregated):
    """Хронология подписок без отсечки published >= linked.

    Штатный UnAggregated наследует диапазон из BaseAggregator и оставляет
    только активности после момента подписки. Здесь связанный автор тот же,
    но в выборку входят и более ранние посты. Схема индексов не меняется.
    """

    def set_query_dict(self):
        should = []
        for link in self.network_array:
            if link.get("link_type") != "follow":
                continue
            linked = link.get("linked_activity") or {}
            if linked.get("activity_class") != "actor":
                continue
            should.append(
                {
                    "bool": {
                        "must": [
                            {"term": {"actor.id": linked["id"]}},
                            {"term": {"actor.type": linked["type"]}},
                        ]
                    }
                }
            )
        self.query_dict = (
            {
                "query": {"bool": {"should": should, "minimum_should_match": 1}},
                "sort": self.get_sort_array(),
            }
            if should
            else None
        )


def subscription_posts(manager: Manager, follower_id: str) -> list[dict]:
    """Лента подписок: все посты авторов, включая опубликованные до подписки."""
    feeds = manager.get_feeds(AllHistoryAggregator(follower_id)) or []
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


def follower_ids(manager: Manager, author_id: str) -> list[str]:
    """Кто подписан на автора: обратный запрос индекса network.

    followed_ids читает исходящие связи (actor_id — подписчик). Здесь
    linked_activity.id — текущий пользователь, а идентификатор подписчика — actor_id.
    """
    result = manager.execute_raw_network_query(
        {
            "size": manager.max_link_size,
            "query": {
                "bool": {
                    "must": [
                        {"term": {"link_type": "follow"}},
                        {"term": {"linked_activity.activity_class": "actor"}},
                        {"term": {"linked_activity.id": author_id}},
                    ]
                }
            },
        }
    )
    hits = result.get("hits", {}).get("hits", [])
    ids: list[str] = []
    seen: set[str] = set()
    for hit in hits:
        source = hit.get("_source") or {}
        follower_id = source.get("actor_id")
        if not follower_id:
            continue
        follower_id = str(follower_id)
        if follower_id == author_id or follower_id in seen:
            continue
        seen.add(follower_id)
        ids.append(follower_id)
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
    "follower_ids",
]
