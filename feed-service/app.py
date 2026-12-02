import logging
import os

import requests
from flask import Flask, abort, flash, redirect, render_template_string, request, url_for

from feeds import (
    LinkExistError,
    create_manager,
    follow_author,
    followed_ids,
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
<form method="POST" action="{{ url_for('create_post') }}">
    <textarea name="text" rows="4" cols="50" placeholder="Текст поста" required></textarea><br><br>
    <button type="submit">Опубликовать</button>
</form>
"""

AUTHOR_SUBSCRIBE_FORM = """
<form method="POST" action="{{ url_for('subscribe') }}">
    <input type="hidden" name="username" value="{{ username }}">
    <input type="hidden" name="next" value="/users">
    <button type="submit">Подписаться</button>
</form>
"""

SUBSCRIBE_FORM = """
<form method="POST" action="{{ url_for('subscribe') }}">
    <input type="text" name="username" placeholder="Логин" required>
    <button type="submit">Подписаться</button>
</form>
{% if follows %}
<h3>Подписки</h3>
<ul>
  {% for author_id in follows %}
  <li>
    id {{ author_id }}
    <form method="POST" action="{{ url_for('subscribe') }}" style="display: inline;">
        <input type="hidden" name="author_id" value="{{ author_id }}">
        <input type="hidden" name="action" value="unfollow">
        <button type="submit">Отписаться</button>
    </form>
  </li>
  {% endfor %}
</ul>
{% endif %}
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


def require_user():
    user = current_user()
    if user is None:
        return None, redirect("/login")
    return user, None


def subscription_redirect():
    if request.form.get("next") == "/users":
        return redirect("/users")
    return redirect(url_for("feed"))


manager = create_manager()


@app.route("/feed/home")
def home():
    user, response = require_user()
    if response is not None:
        return response
    author_id = str(user["id"])
    return render_template_string(
        HTML_PAGE,
        title="Домашняя лента",
        body=render_template_string(POST_FORM),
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
    author_id = str(author["id"])
    if author_id == str(user["id"]):
        body = ""
    else:
        body = render_template_string(
            AUTHOR_SUBSCRIBE_FORM,
            username=author["username"],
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
    follows = followed_ids(manager, follower_id)
    return render_template_string(
        HTML_PAGE,
        title="Лента",
        body=render_template_string(SUBSCRIBE_FORM, follows=follows),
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
    flash(f"Вы подписались на {target['username']}. Новые посты появятся в ленте.")
    return subscription_redirect()
