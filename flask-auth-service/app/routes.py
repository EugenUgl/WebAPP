# app/routes.py
import uuid

from flask import Blueprint, flash, jsonify, redirect, render_template_string, request, url_for
from flask_security import current_user, login_user
from sqlalchemy import text
from werkzeug.security import generate_password_hash, check_password_hash

from .models import User
from shared_auth import db
from .events import publish_user_registered

auth = Blueprint("auth", __name__)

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


@auth.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username").strip()
        password = request.form.get("password")

        # Блокировка до конца транзакции: два одновременных запроса
        # не смогут оба стать первым пользователем (владельцем)
        if db.engine.dialect.name == "postgresql":
            db.session.execute(text("SELECT pg_advisory_xact_lock(hashtext('users_owner_lock'))"))

        if User.query.filter_by(username=username).first():
            db.session.rollback()
            flash("Этот логин уже занят!")
            return redirect(url_for("auth.register"))

        is_first = db.session.query(User.id).first() is None
        new_user = User(
            username=username,
            password_hash=generate_password_hash(password),
            is_owner=is_first,
            is_admin=is_first,
            fs_uniquifier=uuid.uuid4().hex,
        )
        db.session.add(new_user)
        db.session.commit()

        publish_user_registered(new_user.username)

        flash("Регистрация успешна! Войдите.")
        return redirect(url_for("auth.login"))

    return render_template_string(HTML_REGISTER)


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username").strip()
        password = request.form.get("password")
        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password_hash, password):
            # Сессию открывает Flask-Security. Хеш уже проверен werkzeug (scrypt).
            login_user(user)
            return redirect("/dashboard")
        flash("Неверный логин или пароль!")

    return render_template_string(HTML_LOGIN)


@auth.route("/internal/me")
def internal_me():
    """Кто держит сессию. Снаружи шлюз этот путь не выпускает."""
    if not current_user.is_authenticated:
        return jsonify({"error": "unauthorized"}), 401
    return jsonify({"id": current_user.id, "username": current_user.username})


@auth.route("/internal/users")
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


@auth.route("/internal/users/<username>")
def internal_user(username):
    """Поиск автора подписки по логину. Снаружи шлюз этот путь не выпускает."""
    if not current_user.is_authenticated:
        return jsonify({"error": "unauthorized"}), 401
    user = User.query.filter_by(username=username).first()
    if user is None:
        return jsonify({"error": "not found"}), 404
    return jsonify({"id": user.id, "username": user.username})
