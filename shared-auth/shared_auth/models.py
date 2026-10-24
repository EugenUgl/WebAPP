"""Модели пользователя и роли, общие для сервисов идентичности."""

from flask_security.models import fsqla_v3 as fsqla

#: Ключ, под которым готовые модели кешируются на объекте `db`.
_CACHE_ATTR = "_shared_auth_models"


def define_models(db):
    """Объявить (один раз на объект `db`) модели `User` и `Role`.

    Модели должны называться ровно ``User`` и ``Role``: только эти имена
    подхватывает ``FsModels.set_db_info`` при построении relationship.

    Повторные вызовы возвращают уже созданные классы: тесты создают приложение
    на каждый тест, а SQLAlchemy не позволяет объявлять один и тот же класс
    поверх того же ``db`` дважды.
    """
    cached = getattr(db, _CACHE_ATTR, None)
    if cached is not None:
        return cached

    fsqla.FsModels.set_db_info(db, user_table_name="user", role_table_name="role")

    class Role(db.Model, fsqla.FsRoleMixin):
        pass

    class User(db.Model, fsqla.FsUserMixin):
        # Отображаемое имя, которое пользователь меняет в личном кабинете.
        # Логин (username) для этого не подходит: он участвует во входе.
        display_name = db.Column(db.String(80), nullable=True)

    setattr(db, _CACHE_ATTR, (User, Role))
    return User, Role
