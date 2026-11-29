"""Первичное создание БД hotel при старте контейнера web.

Ждёт, пока PostgreSQL (контейнер hotel_db) начнёт принимать подключения, и, если БД hotel
ещё нет, запускает db/deploy.py (роли, схема, функции, права, демо-данные).
Если БД уже создана (данные лежат в томе pgdata), ничего не делает.
"""
import os
import subprocess
import sys
import time

import psycopg

HOST = os.environ.get("DB_HOST", "db")
PASSWORD = os.environ["POSTGRES_PASSWORD"]

for attempt in range(60):
    try:
        conn = psycopg.connect(host=HOST, user="postgres", password=PASSWORD, dbname="postgres", autocommit=True)
        break
    except psycopg.OperationalError:
        print("init_db: ожидание PostgreSQL...", flush=True)
        time.sleep(2)
else:
    sys.exit("init_db: PostgreSQL недоступен")

with conn:
    exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = 'hotel'").fetchone()

if exists:
    print("init_db: БД hotel уже существует", flush=True)
else:
    print("init_db: создание БД hotel (db/deploy.py)", flush=True)
    subprocess.run([sys.executable, "/var/www/hotel/db/deploy.py", "--host", HOST],
                   env={**os.environ, "PGPASSWORD": PASSWORD}, check=True, stdin=subprocess.DEVNULL)
