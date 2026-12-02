from flask_login import UserMixin
from . import db, login_manager

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    # Владелец всегда один: первый зарегистрированный пользователь
    is_owner = db.Column(db.Boolean, nullable=False, default=False, server_default="false")
    is_admin = db.Column(db.Boolean, nullable=False, default=False, server_default="false")


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))
