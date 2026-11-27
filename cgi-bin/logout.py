#!/usr/bin/env python3
"""Выход из системы: удаление сеанса в БД и cookie."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db
from app.cgi_io import redirect
from app.web import SESSION_COOKIE, run


def handler(ctx):
    if ctx.token:
        db.call(ctx.conn, "SELECT fn_logout(%s)", (ctx.token,))
    return redirect("login.py").set_cookie(SESSION_COOKIE, "", max_age=0)


run(handler, public=True)
