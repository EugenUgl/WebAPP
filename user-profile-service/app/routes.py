import json
import os
from functools import wraps
from urllib.error import URLError
from urllib.request import Request, urlopen

from flask import Blueprint, abort, current_app, flash, redirect, render_template_string, request
from flask_security import current_user, logout_user

from shared_auth import User, db

profile = Blueprint("profile", __name__)

FEED_SERVICE_URL = os.environ.get("FEED_SERVICE_URL", "http://feed-service:5000").rstrip("/")

HTML_DASHBOARD = """
<!DOCTYPE html>
<html>
<head><title>Личный кабинет</title></head>
<body style="font-family: Arial, sans-serif; margin: 40px;">
    <h2>Личный кабинет микросервиса</h2>
    <p>Привет, <strong>{{ current_user.username }}</strong>!</p>
    <p>Вы успешно авторизованы в Docker-контейнере.</p>
    <p>
        <a href="/feed/home">Домашняя лента</a>
        &nbsp;|&nbsp;
        <a href="/feed">Лента</a>
        &nbsp;|&nbsp;
        <a href="/books">Книги</a>
    </p>
    <p><a href="/users">Пользователи</a></p>
    <a href="/logout">Выйти из аккаунта</a>
</body>
</html>
"""

HTML_USERS = """
<!DOCTYPE html>
<html>
<head><title>Пользователи</title></head>
<body style="font-family: Arial, sans-serif; margin: 40px;">
    <h2>Пользователи</h2>
    {% with messages = get_flashed_messages() %}
      {% if messages %}{% for msg in messages %}<p style="color: green;">{{ msg }}</p>{% endfor %}{% endif %}
    {% endwith %}
    <table border="1" cellpadding="6" style="border-collapse: collapse;">
        <tr>
            <th>id</th>
            <th>Логин</th>
            <th>Роль</th>
            <th>Лента</th>
            {% if current_user.is_admin %}<th>Действия</th>{% endif %}
        </tr>
        {% for user in users %}
        <tr>
            <td>{{ user.id }}</td>
            <td>{{ user.username }}</td>
            <td>
                {% if user.is_owner %}Владелец
                {% elif user.is_admin %}Администратор
                {% else %}Пользователь{% endif %}
            </td>
            <td>
                <a href="/feed/users/{{ user.username }}">Лента</a>
                {% if user.id != current_user.id %}
                <form method="POST" action="/feed/subscriptions" style="margin: 0;">
                    <input type="hidden" name="next" value="/users">
                    {% if user.id|string in followed_ids %}
                    <input type="hidden" name="author_id" value="{{ user.id }}">
                    <input type="hidden" name="action" value="unfollow">
                    <button type="submit">Отписаться</button>
                    {% else %}
                    <input type="hidden" name="username" value="{{ user.username }}">
                    <button type="submit">Подписаться</button>
                    {% endif %}
                </form>
                {% endif %}
            </td>
            {% if current_user.is_admin %}
            <td>
                {% if not user.is_owner %}
                <form method="POST" action="/users/{{ user.id }}/admin" style="margin: 0;">
                    {% if user.is_admin %}
                    <input type="hidden" name="is_admin" value="0">
                    <button type="submit">Снять права</button>
                    {% else %}
                    <input type="hidden" name="is_admin" value="1">
                    <button type="submit">Назначить администратором</button>
                    {% endif %}
                </form>
                {% endif %}
            </td>
            {% endif %}
        </tr>
        {% endfor %}
    </table>
    <p><a href="/dashboard">Назад в кабинет</a></p>
</body>
</html>
"""


def admin_required(view):
    """Пускает только администраторов (включая владельца); гостя отправляет на вход."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect("/login")
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)

    return wrapper


def followed_author_ids() -> set[str]:
    """Идентификаторы подписок из сервиса ленты. Сбой ленты не ломает таблицу."""
    cookie = request.headers.get("Cookie")
    if not cookie:
        return set()
    outgoing = Request(
        f"{FEED_SERVICE_URL}/internal/following",
        headers={"Cookie": cookie},
    )
    try:
        with urlopen(outgoing, timeout=5) as response:
            if response.status != 200:
                current_app.logger.warning("Список подписок ответил %s", response.status)
                return set()
            payload = json.load(response)
    except (URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
        current_app.logger.warning("Список подписок недоступен: %s", exc)
        return set()
    ids = payload.get("ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        return set()
    return {str(item) for item in ids}


@profile.route("/dashboard")
def dashboard():
    if not current_user.is_authenticated:
        return redirect("/login")
    return render_template_string(HTML_DASHBOARD)


@profile.route("/users")
def users():
    if not current_user.is_authenticated:
        return redirect("/login")
    all_users = User.query.order_by(User.id).all()
    return render_template_string(
        HTML_USERS,
        users=all_users,
        followed_ids=followed_author_ids(),
    )


@profile.route("/users/<int:user_id>/admin", methods=["POST"])
@admin_required
def set_admin(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    if user.is_owner:
        abort(400, description="Роль владельца изменить нельзя.")

    user.is_admin = request.form.get("is_admin") == "1"
    db.session.commit()

    flash(f"Права пользователя {user.username} обновлены.")
    return redirect("/users")


@profile.route("/logout")
def logout():
    if current_user.is_authenticated:
        logout_user()
    return redirect("/login")
