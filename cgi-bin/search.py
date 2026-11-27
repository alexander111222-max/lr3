#!/usr/bin/env python3
"""Поиск свободных номеров (ФТ-6). Метод GET — параметры видны в адресной строке и могут
передаваться другими модулями (например, страницей дизайнера: search.py?check_in=...&format=json)."""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html
from app.cgi_io import json_response
from app.html import STAFF, esc
from app.validate import Validator
from app.web import run


def handler(ctx):
    req = ctx.req
    today = date.today()
    cats = {str(c["category_id"]): c["name"] for c in db.rows(ctx.conn, "SELECT * FROM room_category ORDER BY 1")}
    values = {"check_in": req.get("check_in", today.isoformat()),
              "check_out": req.get("check_out", (today + timedelta(days=1)).isoformat()),
              "guests": req.get("guests", "1"), "category": req.get("category")}
    errors, results = {}, None

    if req.get("check_in"):
        v = Validator(req)
        ci = v.date("check_in", "Дата заезда", min_value=today, max_value=today + timedelta(days=730))
        co = v.date("check_out", "Дата выезда", min_value=today + timedelta(days=1))
        guests = v.integer("guests", "Число гостей", min_value=1, max_value=4)
        cat = v.choice("category", "Категория", cats, required=False)
        if ci and co:
            v.check(co > ci, "check_out", "Дата выезда должна быть позже даты заезда (БП-3)")
            v.check((co - ci).days <= 30, "check_out", "Максимальный срок проживания — 30 суток")
        if req.wants_json:
            v.done()
        errors = v.errors
        if not errors:
            with db.atomic(ctx.conn):
                results = db.rows(ctx.conn, "SELECT * FROM fn_find_free_rooms(%s, %s, %s::smallint, %s::smallint)",
                                  (ci, co, cat, guests))
            if req.wants_json:
                return json_response({"ok": True, "nights": (co - ci).days, "rooms": results})

    form = html.form("search.py", (
        html.field("Дата заезда", html.input_("check_in", values["check_in"], "date", required=True,
                                              min=today.isoformat()), "check_in", errors)
        + html.field("Дата выезда", html.input_("check_out", values["check_out"], "date", required=True),
                     "check_out", errors)
        + html.field("Гостей", html.input_("guests", values["guests"], "number", min=1, max=4, required=True),
                     "guests", errors)
        + html.field("Категория", html.select("category", cats, values["category"], empty="Любая"),
                     "category", errors)
    ), method="get", submit="Найти", cls="form form-inline")

    body = html.errors_box(errors) + form
    if results is not None:
        nights = (date.fromisoformat(values["check_out"]) - date.fromisoformat(values["check_in"])).days
        body += f"<h2>Свободно номеров: {len(results)} (ночей: {nights})</h2>" + html.table(
            ["Номер", "Этаж", "Категория", "Мест", "Стоимость", ""],
            [[r["room_number"], r["floor"], esc(r["category_name"]), r["max_guests"], html.money(r["total_cost"]),
              html.link(html.url("booking_new.py", room_id=r["room_id"], check_in=values["check_in"],
                                 check_out=values["check_out"], guests=values["guests"]), "Оформить", "btn")]
             for r in results], empty="Свободных номеров по заданным условиям нет")
    return ctx.page("Поиск свободных номеров", body)


run(handler, roles=STAFF)
