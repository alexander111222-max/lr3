"""Развёртывание БД АИС «Гостиница» в PostgreSQL.

Запуск (из корня проекта):
    python db/deploy.py                 # создать роли и БД (если БД уже есть — ошибка)
    python db/deploy.py --drop          # пересоздать БД с нуля
    python db/deploy.py --superuser postgres --host 127.0.0.1 --port 5432

Пароль суперпользователя берётся из переменной PGPASSWORD или запрашивается.
Пароли прикладных ролей берутся из config.ini (секция [roles]).
"""
import argparse
import configparser
import getpass
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = Path(__file__).resolve().parent
SCRIPTS = ["02_schema.sql", "03_functions.sql", "04_views.sql", "07_portal_schema.sql", "08_portal_functions.sql",
           "05_grants.sql", "09_portal_grants.sql", "06_seed.sql", "10_portal_seed.sql"]


def sql_literal(value: str) -> str:
    return value.replace("'", "''")


def load_config() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None)
    path = Path(os.environ.get("HOTEL_CONFIG", ROOT / "config.ini"))
    if not path.exists():
        path = ROOT / "config.example.ini"
        print(f"! config.ini не найден, используются значения из {path.name}")
    cfg.read(path, encoding="utf-8")
    return cfg


def connect(args, password, dbname):
    return psycopg.connect(host=args.host, port=args.port, user=args.superuser, password=password,
                           dbname=dbname, autocommit=True)


def main():
    cfg = load_config()
    p = argparse.ArgumentParser(description="Развёртывание БД АИС «Гостиница»")
    p.add_argument("--host", default=cfg.get("database", "host", fallback="127.0.0.1"))
    p.add_argument("--port", default=cfg.get("database", "port", fallback="5432"))
    p.add_argument("--dbname", default=cfg.get("database", "dbname", fallback="hotel"))
    p.add_argument("--superuser", default="postgres")
    p.add_argument("--drop", action="store_true", help="удалить и создать БД заново")
    args = p.parse_args()

    password = os.environ.get("PGPASSWORD")
    if password is None and sys.stdin.isatty():
        password = getpass.getpass(f"Пароль суперпользователя {args.superuser}: ") or None

    # 1. Роли и база данных (в служебной БД postgres)
    roles_sql = (DB_DIR / "01_roles.sql").read_text(encoding="utf-8")
    for key, opt in (("DBA_PASSWORD", "dba_password"), ("WEB_PASSWORD", "web_password"),
                     ("ANALYST_PASSWORD", "analyst_password"), ("PUBLIC_PASSWORD", "public_password")):
        roles_sql = roles_sql.replace("{{%s}}" % key, sql_literal(cfg.get("roles", opt)))

    with connect(args, password, "postgres") as conn:
        print("> 01_roles.sql")
        conn.execute(roles_sql)
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (args.dbname,)).fetchone()
        if exists and args.drop:
            print(f"> DROP DATABASE {args.dbname}")
            conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s "
                         "AND pid <> pg_backend_pid()", (args.dbname,))
            conn.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(args.dbname)))
            exists = None
        if exists:
            sys.exit(f"БД {args.dbname} уже существует. Запустите с --drop для пересоздания.")
        print(f"> CREATE DATABASE {args.dbname}")
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER hotel_owner ENCODING 'UTF8' TEMPLATE template0")
                     .format(sql.Identifier(args.dbname)))

    # 2. Объекты БД — каждый скрипт в своей транзакции
    with connect(args, password, args.dbname) as conn:
        conn.autocommit = False
        for name in SCRIPTS:
            print(f"> {name}")
            with conn.transaction():
                conn.execute((DB_DIR / name).read_text(encoding="utf-8"))
        conn.autocommit = True
        stats = conn.execute("SELECT (SELECT count(*) FROM hotel.room), (SELECT count(*) FROM hotel.booking), "
                             "(SELECT count(*) FROM hotel.guest)").fetchone()
        print(f"Готово: номеров {stats[0]}, броней {stats[1]}, гостей {stats[2]}")


if __name__ == "__main__":
    main()
