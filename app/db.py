"""Подключение CGI-сервиса к СУБД PostgreSQL.

Используются две учётные записи (роль «Администратор БД», скрипт db/01_roles.sql):
  * web    — hotel_web (группа hotel_operators): чтение и изменение через хранимые функции;
  * report — hotel_analyst (группа hotel_readers): только чтение отчётов, без персональных данных.
"""
from contextlib import contextmanager

import psycopg
from psycopg import errors
from psycopg.rows import dict_row

from .config import get_config

ROLE_KEYS = {"web": ("web_user", "web_password"), "report": ("analyst_user", "analyst_password"),
             "public": ("public_user", "public_password"), "admin": ("dba_user", "dba_password")}

# Сообщения для нарушений ограничений целостности (на случай обхода проверок в функциях)
CONSTRAINT_MESSAGES = {
    "excl_booking_room_overlap": "Номер уже забронирован на пересекающиеся даты (БП-1)",
    "chk_booking_dates": "Дата выезда должна быть позже даты заезда (БП-3)",
    "chk_booking_max_stay": "Максимальный срок проживания — 30 суток",
    "ux_guest_document": "Гость с таким документом уже зарегистрирован",
    "guest_phone_check": "Некорректный номер телефона",
    "guest_email_check": "Некорректный адрес электронной почты",
    "chk_guest_doc_date": "Дата выдачи документа должна быть позже даты рождения",
    "ux_cleaning_active": "Для номера уже есть незавершённое задание на уборку",
}


class UserError(Exception):
    """Ошибка, текст которой можно показать пользователю (нарушение бизнес-правила)."""


def connect(kind="web", app_user=None):
    cfg = get_config()
    user_key, pwd_key = ROLE_KEYS[kind]
    conn = psycopg.connect(
        host=cfg.get("database", "host"), port=cfg.get("database", "port"),
        dbname=cfg.get("database", "dbname"),
        user=cfg.get("roles", user_key), password=cfg.get("roles", pwd_key),
        row_factory=dict_row, connect_timeout=5, application_name=f"hotel-cgi-{kind}",
        options="-c search_path=hotel,public",
        autocommit=True,           # каждая изменяющая операция — явная транзакция в call()
    )
    if app_user:
        set_app_user(conn, app_user)
    return conn


def set_app_user(conn, login):
    # логин сотрудника попадает в журнал аудита (trg_audit) — БТ-15
    conn.execute("SELECT set_config('hotel.app_user', %s, false)", (login,))


def translate(exc):
    """Преобразование исключения СУБД в понятное пользователю сообщение."""
    if isinstance(exc, errors.RaiseException):          # RAISE EXCEPTION в хранимой функции (P0001)
        return exc.diag.message_primary
    if isinstance(exc, errors.IntegrityError):
        name = exc.diag.constraint_name or ""
        return CONSTRAINT_MESSAGES.get(name, f"Нарушено ограничение целостности данных ({name})")
    if isinstance(exc, errors.InsufficientPrivilege):
        return "Недостаточно прав роли СУБД для выполнения операции"
    if isinstance(exc, errors.QueryCanceled):
        return "Превышено время выполнения запроса"
    return None


@contextmanager
def atomic(conn):
    """Транзакция: при ошибке всё откатывается (БТ-17); ошибки бизнес-правил -> UserError."""
    try:
        with conn.transaction():
            yield
    except psycopg.Error as exc:
        msg = translate(exc)
        if msg is None:
            raise
        raise UserError(msg) from exc


def call(conn, sql, params=()):
    """Выполнить изменяющую операцию (хранимую функцию) в отдельной транзакции."""
    with atomic(conn):
        cur = conn.execute(sql, params)
        return cur.fetchone() if cur.description else None


def rows(conn, sql, params=()):
    return conn.execute(sql, params).fetchall()


def one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()
