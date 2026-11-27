#!/usr/bin/env python3
"""JSON-API для интеграции с web-интерфейсом (JavaScript страницы дизайнера GUI).

GET  api.py?action=whoami                         — текущий пользователь
GET  api.py?action=rooms[&category=ID]            — «шахматка» на сегодня
GET  api.py?action=free_rooms&check_in=&check_out=&guests=[&category=]
GET  api.py?action=quote&category=&check_in=&check_out=[&guest_id=]   — расчёт стоимости по суткам
GET  api.py?action=categories | services
Изменяющие операции выполняются POST-запросами к booking.py, guest.py, cleaning.py
с параметром format=json (или заголовком Accept: application/json).
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db
from app.cgi_io import json_response
from app.validate import Validator
from app.web import NotFound, run


def handler(ctx):
    req, conn = ctx.req, ctx.conn
    v = Validator(req)
    action = v.choice("action", "action", {"whoami", "rooms", "free_rooms", "quote", "categories", "services"})
    v.done()
    today = date.today()

    if action == "whoami":
        return json_response({"ok": True, "user": {k: ctx.user[k] for k in ("login", "full_name", "role", "floors")}})
    if action == "categories":
        return json_response({"ok": True, "categories": db.rows(conn, "SELECT * FROM room_category ORDER BY 1")})
    if action == "services":
        return json_response({"ok": True, "services": db.rows(conn, "SELECT * FROM service WHERE is_active ORDER BY 1")})
    if action == "rooms":
        cat = v.integer("category", "category", required=False, min_value=1, max_value=100)
        v.done()
        return json_response({"ok": True, "rooms": db.rows(
            conn, "SELECT * FROM v_room_board WHERE %s::int IS NULL OR category_id = %s ORDER BY room_number", (cat, cat))})

    ci = v.date("check_in", "Дата заезда", min_value=today, max_value=today + timedelta(days=730))
    co = v.date("check_out", "Дата выезда", min_value=today + timedelta(days=1))
    if ci and co:
        v.check(co > ci, "check_out", "Дата выезда должна быть позже даты заезда (БП-3)")
    if action == "free_rooms":
        guests = v.integer("guests", "Число гостей", min_value=1, max_value=4)
        cat = v.integer("category", "Категория", required=False, min_value=1, max_value=100)
        v.done()
        with db.atomic(conn):
            rooms = db.rows(conn, "SELECT * FROM fn_find_free_rooms(%s, %s, %s::smallint, %s::smallint)",
                            (ci, co, cat, guests))
        return json_response({"ok": True, "rooms": rooms})
    if action == "quote":
        cat = v.integer("category", "Категория", min_value=1, max_value=100)
        guest_id = v.integer("guest_id", "Гость", required=False, min_value=1, max_value=10**9)
        v.done()
        loyalty = "regular"
        if guest_id:
            g = db.one(conn, "SELECT loyalty FROM guest WHERE guest_id = %s", (guest_id,))
            if g is None:
                raise NotFound("Гость не найден")
            loyalty = g["loyalty"]
        with db.atomic(conn):
            nights = db.rows(conn, "SELECT * FROM fn_calc_stay_cost(%s::smallint, %s, %s, %s)", (cat, ci, co, loyalty))
        return json_response({"ok": True, "nights": nights, "total": sum(n["price"] for n in nights)})
    raise NotFound()


run(handler)
