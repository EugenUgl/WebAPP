# app/routes.py
from flask import Blueprint, flash, redirect, render_template_string, request, url_for
from flask_security import logout_user, verify_password
from shared_auth import create_user, get_datastore, login_and_commit

from . import db
from .events import publish_user_registered  # <-- Импорт нашей функции
from .models import User

auth = Blueprint("auth", __name__)

#: Страница личного кабинета живёт в отдельном микросервисе (user-profile-service).
PROFILE_PATH = "/user/profile"

#: Атрибуты, по которым разрешён вход (совпадают с настройками Flask-Security).
IDENTITY_ATTRIBUTES = ("username", "email")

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
        <input type="email" name="email" placeholder="Email" required><br><br>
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
        <input type="text" name="username" placeholder="Логин или Email" required><br><br>
        <input type="password" name="password" placeholder="Пароль" required><br><br>
        <button type="submit">Войти</button>
    </form>
    <p>Еще нет аккаунта? <a href="{{ url_for('auth.register') }}">Зарегистрироваться</a></p>
</body>
</html>
"""

# --- Маршруты ---


def _find_user_by_identity(value):
    """Найти пользователя по логину или email."""
    for attribute in IDENTITY_ATTRIBUTES:
        user = User.query.filter(getattr(User, attribute) == value).first()
        if user:
            return user
    return None


@auth.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Заполните логин, email и пароль!")
            return redirect(url_for("auth.register"))

        if User.query.filter_by(username=username).first():
            flash("Этот логин уже занят!")
            return redirect(url_for("auth.register"))

        if User.query.filter_by(email=email).first():
            flash("Этот email уже зарегистрирован!")
            return redirect(url_for("auth.register"))

        # Пользователь создаётся через датастор Flask-Security: он проставляет
        # обязательные `active` и `fs_uniquifier`. Обёртка `create_user` из
        # shared_auth дополнительно хеширует пароль — сам датастор сохранил бы
        # переданное значение как есть.
        new_user = create_user(get_datastore(), username=username, email=email, password=password)
        db.session.commit()

        # Отправляем событие в NATS
        publish_user_registered(new_user.username)

        flash("Регистрация успешна! Войдите.")
        return redirect(url_for("auth.login"))

    return render_template_string(HTML_REGISTER)


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identity = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = _find_user_by_identity(identity)

        if user and verify_password(password, user.password):
            # Вход выполняется обёрткой из shared_auth: она кладёт в сессию
            # идентификатор, который понимает и сервис личного кабинета.
            login_and_commit(db, user, authn_via=["password"])
            return redirect(PROFILE_PATH)
        flash("Неверный логин или пароль!")

    return render_template_string(HTML_LOGIN)


@auth.route("/logout")
def logout():
    logout_user()
    return redirect(url_for("auth.login"))
