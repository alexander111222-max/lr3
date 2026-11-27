#!/usr/bin/env python3
"""Уведомления сотрудника: адресные и для его роли (онлайн-брони, заявки, отзывы, остатки склада)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html
from app.cgi_io import json_response, redirect
from app.html import ALL, esc
from app.web import run


def handler(ctx):
    u = ctx.user
    if ctx.req.method == "POST":
        n = db.call(ctx.conn, "SELECT fn_notifications_read(%s) AS n", (u["employee_id"],))["n"]
        return redirect(html.url("notifications.py", msg=f"Отмечено прочитанными: {n}"))
    rows = db.rows(ctx.conn, """SELECT * FROM notification
                                 WHERE employee_id = %s OR role = %s::employee_role
                                 ORDER BY read_at IS NULL DESC, created_at DESC LIMIT 60""", (u["employee_id"], u["role"]))
    if ctx.req.wants_json:
        return json_response({"ok": True, "notifications": rows})
    body = html.form("notifications.py", "", submit="Отметить все прочитанными", cls="form")
    for n in rows:
        link = html.link(n["link"], "Открыть →") if n["link"] else ""
        body += (f'<div class="notif{" unread" if not n["read_at"] else ""}"><div style="flex:1"><b>{esc(n["title"])}</b>'
                 f'<div class="muted">{esc(n["body"])}</div></div><div class="muted small">{html.dt(n["created_at"])}<br>{link}</div></div>')
    if not rows:
        body += html.alert("Уведомлений нет", "info")
    return ctx.page("Уведомления", body)


run(handler, roles=ALL)
