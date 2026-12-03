# app/routes.py
import json
import os
from functools import wraps
from urllib.error import URLError
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, jsonify, render_template_string, request, redirect, url_for, flash, abort
from flask_login import login_user, login_required, logout_user, current_user
from sqlalchemy import text
from werkzeug.security import generate_password_hash, check_password_hash
from .models import User
from . import db
from .events import publish_user_registered # <-- Импорт нашей функции

auth = Blueprint('auth', __name__)

FEED_SERVICE_URL = os.environ.get("FEED_SERVICE_URL", "http://feed-service:5000").rstrip("/")

# --- HTML-шаблоны ---

HTML_REGISTER = """
<!DOCTYPE html>
<html>
<head><title>Регистрация</title></head>
<body style="font-family: Arial, sans-serif; margin: 40px;">
    <h2>Регистрация нового пользователя</h2>
    {% with messages = get_flashed_messages() %}
      {% if messages %}{% for msg in messages %}<p style="color: red;">{{ msg }}</p>{% endfor %}{% endif %}
    {% endwith %}
    <form method="POST">
        <input type="text" name="username" placeholder="Логин" required><br><br>
        <input type="password" name="password" placeholder="Пароль" required><br><br>
        <button type="submit">Зарегистрироваться</button>
    </form>
    <p>Уже есть аккаунт? <a href="{{ url_for('auth.login') }}">Войти</a></p>
</body>
</html>
"""

HTML_LOGIN = """
<!DOCTYPE html>
<html>
<head><title>Вход</title></head>
<body style="font-family: Arial, sans-serif; margin: 40px;">
    <h2>Вход в аккаунт</h2>
    {% with messages = get_flashed_messages() %}
      {% if messages %}{% for msg in messages %}<p style="color: red;">{{ msg }}</p>{% endfor %}{% endif %}
    {% endwith %}
    <form method="POST">
        <input type="text" name="username" placeholder="Логин" required><br><br>
        <input type="password" name="password" placeholder="Пароль" required><br><br>
        <button type="submit">Войти</button>
    </form>
    <p>Еще нет аккаунта? <a href="{{ url_for('auth.register') }}">Зарегистрироваться</a></p>
</body>
</html>
"""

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
    </p>
    <p><a href="{{ url_for('auth.users') }}">Пользователи</a></p>
    <a href="{{ url_for('auth.logout') }}">Выйти из аккаунта</a>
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
                <form method="POST" action="{{ url_for('auth.set_admin', user_id=user.id) }}" style="margin: 0;">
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
    <p><a href="{{ url_for('auth.dashboard') }}">Назад в кабинет</a></p>
</body>
</html>
"""

# --- Декораторы прав доступа ---

def admin_required(view):
    """Пускает только администраторов (включая владельца); гостя отправляет на вход."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login'))
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def owner_required(view):
    """Пускает только владельца; гостя отправляет на вход."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login'))
        if not current_user.is_owner:
            abort(403)
        return view(*args, **kwargs)
    return wrapper

# --- Маршруты ---

@auth.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username').strip()
        password = request.form.get('password')

        # Блокировка до конца транзакции: два одновременных запроса
        # не смогут оба стать первым пользователем (владельцем)
        if db.engine.dialect.name == 'postgresql':
            db.session.execute(text("SELECT pg_advisory_xact_lock(hashtext('users_owner_lock'))"))

        if User.query.filter_by(username=username).first():
            db.session.rollback()  # снимаем блокировку
            flash('Этот логин уже занят!')
            return redirect(url_for('auth.register'))

        is_first = db.session.query(User.id).first() is None
        new_user = User(
            username=username,
            password_hash=generate_password_hash(password),
            is_owner=is_first,
            is_admin=is_first,
        )
        db.session.add(new_user)
        db.session.commit()
        
        # Отправляем событие в NATS
        publish_user_registered(new_user.username)
        
        flash('Регистрация успешна! Войдите.')
        return redirect(url_for('auth.login'))

    return render_template_string(HTML_REGISTER)

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username').strip()
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('auth.dashboard'))
        flash('Неверный логин или пароль!')

    return render_template_string(HTML_LOGIN)

@auth.route('/dashboard')
@login_required
def dashboard():
    return render_template_string(HTML_DASHBOARD)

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


@auth.route('/users')
@login_required
def users():
    all_users = User.query.order_by(User.id).all()
    return render_template_string(
        HTML_USERS,
        users=all_users,
        followed_ids=followed_author_ids(),
    )

@auth.route('/users/<int:user_id>/admin', methods=['POST'])
@admin_required
def set_admin(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)
    if user.is_owner:
        abort(400, description='Роль владельца изменить нельзя.')

    user.is_admin = request.form.get('is_admin') == '1'
    db.session.commit()

    flash(f'Права пользователя {user.username} обновлены.')
    return redirect(url_for('auth.users'))

@auth.route('/internal/me')
def internal_me():
    """Кто держит сессию. Снаружи шлюз этот путь не выпускает."""
    if not current_user.is_authenticated:
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"id": current_user.id, "username": current_user.username})


@auth.route('/internal/users')
def internal_users():
    """Поиск пользователей по идентификаторам. Снаружи шлюз этот путь не выпускает.

    Сегмента после users нет, поэтому маршрут не перехватывает /internal/users/<логин>.
    """
    if not current_user.is_authenticated:
        return jsonify({"error": "unauthorized"}), 401
    raw = request.args.get("ids")
    if raw is None or not raw.strip():
        return jsonify([])
    ordered = [part.strip() for part in raw.split(",") if part.strip()]
    if not ordered:
        return jsonify([])
    numeric = []
    for item in ordered:
        try:
            numeric.append(int(item))
        except ValueError:
            continue
    found = {}
    if numeric:
        for user in User.query.filter(User.id.in_(numeric)).all():
            found[user.id] = user
    result = []
    for item in ordered:
        try:
            user = found.get(int(item))
        except ValueError:
            continue
        if user is not None:
            result.append({"id": user.id, "username": user.username})
    return jsonify(result)


@auth.route('/internal/users/<username>')
def internal_user(username):
    """Поиск автора подписки по логину. Снаружи шлюз этот путь не выпускает."""
    if not current_user.is_authenticated:
        return jsonify({"error": "unauthorized"}), 401
    user = User.query.filter_by(username=username).first()
    if user is None:
        return jsonify({"error": "not found"}), 404
    return jsonify({"id": user.id, "username": user.username})


@auth.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.login'))