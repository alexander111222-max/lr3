#!/usr/bin/env python3
"""Вход сотрудника в систему (ФТ-32). GET — форма, POST — проверка логина/пароля в СУБД."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html
from app.cgi_io import Response, json_response, redirect
from app.config import get_config
from app.validate import Validator
from app.web import SESSION_COOKIE, run


def safe_next(target, role):
    if target and target.startswith("/cgi-bin/") and "//" not in target and "logout" not in target:
        return target
    return "/cgi-bin/" + html.HOME.get(role, "index.py")


def login_form(next_url="", login="", error=None, errors=None):
    body = html.errors_box(errors) + html.form("login.py", (
        html.hidden("next", next_url)
        + html.field("Логин", html.input_("login", login, required=True, autocomplete="username",
                                          maxlength=40, autofocus=True), "login", errors)
        + html.field("Пароль", html.input_("password", "", "password", required=True,
                                           autocomplete="current-password", maxlength=100), "password", errors)
    ), submit="Войти", cls="form form-login")
    return Response(html.page("Вход в систему", body, error=error),
                    status="401 Unauthorized" if error or errors else "200 OK")


def handler(ctx):
    req = ctx.req
    if req.method != "POST":
        if ctx.user:
            return redirect(safe_next(req.get("next"), ctx.user["role"]))
        return login_form(req.get("next"))

    v = Validator(req)
    login = v.string("login", "Логин", max_len=40, min_len=3, pattern=r"[A-Za-z][A-Za-z0-9_.]*",
                     pattern_msg="Логин: латинские буквы, цифры, точка и подчёркивание")
    password = v.string("password", "Пароль", max_len=100)
    if v.errors:
        return login_form(req.get("next"), login or "", errors=v.errors)

    hours = get_config().getint("app", "session_hours", fallback=8)
    row = db.call(ctx.conn, "SELECT * FROM fn_login(%s, %s, %s, %s)", (login, password, req.remote_addr, hours))
    if row is None:
        if req.wants_json:
            return json_response({"ok": False, "error": "Неверный логин или пароль"}, "401 Unauthorized")
        return login_form(req.get("next"), login, error="Неверный логин или пароль")

    resp = (json_response({"ok": True, "role": row["role"], "full_name": row["full_name"]})
            if req.wants_json else redirect(safe_next(req.get("next"), row["role"])))
    return resp.set_cookie(SESSION_COOKIE, row["token"], max_age=hours * 3600)


run(handler, public=True)
