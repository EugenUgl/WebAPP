from flask import Blueprint, render_template, request
from flask_security import auth_required
from shared_auth import get_current_user

from . import db
from .events import publish_profile_updated

profile = Blueprint("profile", __name__)


@profile.route("/user/profile")
@auth_required()
def index():
    """Личный кабинет доступен только авторизованным пользователям.

    У сервиса зарегистрирован стандартный blueprint Flask-Security, поэтому
    декоратор сам перенаправляет анонимного посетителя на `/user/login`.
    """
    return render_template("profile/index.html", user=get_current_user())


@profile.route("/user/profile/display-name", methods=["POST"])
@auth_required()
def update_display_name():
    """Изменить отображаемое имя пользователя."""
    user = get_current_user()
    new_name = (request.form.get("display_name") or "").strip()

    if not new_name:
        return render_template("profile/index.html", user=user, error="Имя не может быть пустым.")

    user.display_name = new_name
    db.session.commit()
    publish_profile_updated(user.username, new_name)

    return render_template("profile/index.html", user=user, message="Имя обновлено.")
