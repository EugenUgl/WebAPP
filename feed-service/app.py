import logging
import os
import re

import requests
from flask import Flask, abort, flash, jsonify, redirect, render_template_string, request, url_for

from feeds import (
    LinkExistError,
    create_manager,
    follow_author,
    followed_ids,
    follower_ids,
    home_posts,
    publish_post,
    subscription_posts,
    unfollow_author,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [Feed] %(message)s",
)
logger = logging.getLogger(__name__)

AUTH_SERVICE_URL = os.environ.get("AUTH_SERVICE_URL", "http://auth-backend:5000").rstrip("/")

app = Flask(__name__)
app.config["SECRET_KEY"] = "super-secret-key-for-sessions"

HTML_PAGE = """
<!DOCTYPE html>
<html>
<head><title>{{ title }}</title></head>
<body style="font-family: Arial, sans-serif; margin: 40px;">
    <h2>{{ title }}</h2>
    <p>
        <a href="{{ url_for('home') }}">Домашняя лента</a>
        &nbsp;|&nbsp;
        <a href="{{ url_for('feed') }}">Лента</a>
        &nbsp;|&nbsp;
        <a href="/dashboard">Кабинет</a>
    </p>
    {% with messages = get_flashed_messages() %}
      {% if messages %}{% for msg in messages %}<p>{{ msg }}</p>{% endfor %}{% endif %}
    {% endwith %}
    {{ body|safe }}
    {% if posts %}
    <ul>
      {% for post in posts %}
      <li>
        <strong>{{ post.extra.username }}</strong>
        <span>{{ post.published }}</span>
        <p>{{ post.extra.text }}</p>
      </li>
      {% endfor %}
    </ul>
    {% else %}
    <p>Пока пусто.</p>
    {% endif %}
</body>
</html>
"""

POST_FORM = """
<form method="POST" action="{{ url_for('create_post') }}" style="margin: 0;">
    <fieldset style="border: 1px solid #ccc; padding: 12px; margin: 0; width: 100%; box-sizing: border-box;">
        <legend>Создать пост</legend>
        <textarea name="text" rows="4" placeholder="Текст поста" required style="width: 100%; box-sizing: border-box;"></textarea><br><br>
        <button type="submit">Опубликовать</button>
    </fieldset>
</form>
"""

AUTHOR_SUBSCRIBE_FORM = """
<form method="POST" action="{{ url_for('subscribe') }}" style="margin: 0;">
    <input type="hidden" name="next" value="{{ next_url }}">
    {% if following %}
    <input type="hidden" name="author_id" value="{{ author_id }}">
    <input type="hidden" name="action" value="unfollow">
    <button type="submit">Отписаться</button>
    {% else %}
    <input type="hidden" name="username" value="{{ username }}">
    <button type="submit">Подписаться</button>
    {% endif %}
</form>
"""

PEOPLE_ROW = """
<fieldset style="border: 1px solid #ccc; padding: 12px; margin: 0 0 16px; width: 100%; box-sizing: border-box;">
  <legend>{{ heading }}</legend>
  <p style="display: flex; gap: 16px; flex-wrap: wrap; margin: 0;">
    {% for person in people %}
    <a href="/feed/users/{{ person.username }}">{{ person.username }}</a>
    {% else %}
    {{ empty_text }}
    {% endfor %}
  </p>
</fieldset>
"""


def current_user():
    """Кто вошёл, решает сервис авторизации. Без сессии — None."""
    try:
        response = requests.get(
            f"{AUTH_SERVICE_URL}/internal/me",
            cookies=request.cookies,
            timeout=5,
        )
    except requests.RequestException as exc:
        logger.error("Сервис авторизации недоступен: %s", exc)
        return None
    if response.status_code != 200:
        return None
    return response.json()


def lookup_user(username: str):
    try:
        response = requests.get(
            f"{AUTH_SERVICE_URL}/internal/users/{username}",
            cookies=request.cookies,
            timeout=5,
        )
    except requests.RequestException as exc:
        logger.error("Не удалось найти пользователя: %s", exc)
        return None
    if response.status_code != 200:
        return None
    return response.json()


def lookup_users(ids: list[str]) -> list[dict]:
    """Логины в порядке идентификаторов. Пустой список или сбой — []."""
    if not ids:
        return []
    try:
        response = requests.get(
            f"{AUTH_SERVICE_URL}/internal/users",
            params={"ids": ",".join(ids)},
            cookies=request.cookies,
            timeout=5,
        )
    except requests.RequestException as exc:
        logger.error("Сервис авторизации недоступен: %s", exc)
        return []
    if response.status_code != 200:
        return []
    try:
        payload = response.json()
    except ValueError:
        logger.error("Некорректный ответ списка пользователей")
        return []
    if not isinstance(payload, list):
        return []
    return [
        item
        for item in payload
        if isinstance(item, dict) and item.get("username")
    ]


def require_user():
    user = current_user()
    if user is None:
        return None, redirect("/login")
    return user, None


_AUTHOR_PAGE = re.compile(r"^/feed/users/[^/\s?#]+$")


def subscription_redirect():
    """Возврат только на таблицу пользователей или страницу автора."""
    next_url = request.form.get("next") or ""
    if next_url == "/users" or _AUTHOR_PAGE.fullmatch(next_url):
        return redirect(next_url)
    return redirect(url_for("feed"))


manager = create_manager()


@app.route("/feed/home")
def home():
    user, response = require_user()
    if response is not None:
        return response
    author_id = str(user["id"])
    subscribers = lookup_users(follower_ids(manager, author_id))
    row = render_template_string(
        PEOPLE_ROW,
        heading="Подписчики",
        people=subscribers,
        empty_text="Нет подписчиков",
    )
    return render_template_string(
        HTML_PAGE,
        title="Домашняя лента",
        body=row + render_template_string(POST_FORM),
        posts=home_posts(manager, author_id),
    )


@app.route("/feed/users/<username>")
def user_feed(username):
    user, response = require_user()
    if response is not None:
        return response
    author = lookup_user(username)
    if author is None:
        abort(404)
    follower_id = str(user["id"])
    author_id = str(author["id"])
    if author_id == follower_id:
        body = ""
    else:
        body = render_template_string(
            AUTHOR_SUBSCRIBE_FORM,
            username=author["username"],
            author_id=author_id,
            following=author_id in followed_ids(manager, follower_id),
            next_url=f"/feed/users/{author['username']}",
        )
    return render_template_string(
        HTML_PAGE,
        title=f"Лента {author['username']}",
        body=body,
        posts=home_posts(manager, author_id),
    )


@app.route("/feed")
def feed():
    user, response = require_user()
    if response is not None:
        return response
    follower_id = str(user["id"])
    authors = lookup_users(followed_ids(manager, follower_id))
    body = render_template_string(
        PEOPLE_ROW,
        heading="Подписки",
        people=authors,
        empty_text="Нет подписок",
    )
    return render_template_string(
        HTML_PAGE,
        title="Лента",
        body=body,
        posts=subscription_posts(manager, follower_id),
    )


@app.route("/feed/posts", methods=["POST"])
def create_post():
    user, response = require_user()
    if response is not None:
        return response
    text = (request.form.get("text") or "").strip()
    if not text:
        flash("Текст поста пуст.")
        return redirect(url_for("home"))
    publish_post(manager, str(user["id"]), user["username"], text)
    flash("Пост опубликован.")
    return redirect(url_for("home"))


@app.route("/internal/following")
def internal_following():
    """Идентификаторы авторов, на которых подписан текущий пользователь.

    Снаружи шлюз путь не выпускает. Страница пользователей читает его напрямую.
    """
    user = current_user()
    if user is None:
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"ids": followed_ids(manager, str(user["id"]))})


@app.route("/feed/subscriptions", methods=["POST"])
def subscribe():
    user, response = require_user()
    if response is not None:
        return response
    follower_id = str(user["id"])

    if request.form.get("action") == "unfollow":
        author_id = (request.form.get("author_id") or "").strip()
        if author_id and author_id != follower_id:
            unfollow_author(manager, follower_id, author_id)
            flash("Подписка снята.")
        return subscription_redirect()

    username = (request.form.get("username") or "").strip()
    target = lookup_user(username)
    if target is None:
        flash("Пользователь не найден.")
        return subscription_redirect()
    author_id = str(target["id"])
    if author_id == follower_id:
        flash("На себя подписываться не нужно: свои посты на домашней ленте.")
        return subscription_redirect()
    try:
        follow_author(manager, follower_id, author_id)
    except LinkExistError:
        flash("Вы уже подписаны на этого пользователя.")
        return subscription_redirect()
    flash(f"Вы подписались на {target['username']}. Его посты появятся в ленте.")
    return subscription_redirect()
