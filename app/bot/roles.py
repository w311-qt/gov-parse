"""Роли пользователей бота."""
from app.config import settings


def is_admin(user_id: int) -> bool:
    return user_id in settings.admin_ids


def role_of(user_id: int) -> str:
    return "admin" if is_admin(user_id) else "user"
