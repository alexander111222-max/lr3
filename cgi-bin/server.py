#!/usr/bin/env python3
"""Данные сервера: переменные окружения CGI (о сервере, о запросе, о клиенте) и сведения о СУБД.
Доступно администратору системы."""
import os
import platform
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html
from app.cgi_io import json_response
from app.html import esc
from app.web import run

GROUPS = {
    "Переменные о сервере": ["SERVER_SOFTWARE", "SERVER_NAME", "SERVER_PORT", "SERVER_PROTOCOL", "GATEWAY_INTERFACE",
                             "DOCUMENT_ROOT"],
    "Переменные о запросе": ["REQUEST_METHOD", "SCRIPT_NAME", "PATH_INFO", "PATH_TRANSLATED", "QUERY_STRING",
                             "CONTENT_TYPE", "CONTENT_LENGTH", "REQUEST_URI", "AUTH_TYPE"],
    "Переменные о клиенте": ["REMOTE_ADDR", "REMOTE_HOST", "REMOTE_PORT", "HTTP_HOST", "HTTP_USER_AGENT",
                             "HTTP_ACCEPT", "HTTP_ACCEPT_LANGUAGE", "HTTP_ACCEPT_ENCODING", "HTTP_REFERER"],
}


def handler(ctx):
    env = ctx.req.env
    info = db.one(ctx.conn, """
        SELECT version() AS version, current_database() AS database, current_user AS db_user,
               session_user AS session_user, inet_server_addr() AS server_addr, inet_server_port() AS server_port,
               current_setting('server_encoding') AS encoding, current_setting('TimeZone') AS timezone,
               pg_size_pretty(pg_database_size(current_database())) AS db_size,
               (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()) AS connections,
               current_setting('hotel.app_user', true) AS app_user, now() AS db_time""")
    if ctx.req.wants_json:
        return json_response({"ok": True, "cgi": {k: env.get(k) for g in GROUPS.values() for k in g},
                              "database": info})
    body = ""
    for title, keys in GROUPS.items():
        body += f"<h2>{esc(title)}</h2>" + html.table(["Переменная", "Значение"],
                                                      [[f"<code>{k}</code>", esc(env.get(k, "—"))] for k in keys])
    body += "<h2>Интерпретатор CGI-сценариев</h2>" + html.dl([
        ("Python", esc(sys.version)), ("Платформа", esc(platform.platform())), ("PID процесса", os.getpid())])
    body += "<h2>Сервер баз данных</h2>" + html.dl([(k, esc(v)) for k, v in info.items()])
    return ctx.page("Данные сервера", body)


run(handler, roles=("sysadmin",))
