#!/usr/bin/env python3
"""Карточка гостя: создание/изменение (ФТ-13), история проживаний, обезличивание ПДн (ФТ-17)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, forms, html
from app.cgi_io import json_response, redirect
from app.html import STAFF, esc
from app.validate import Validator
from app.web import NotFound, run


def handler(ctx):
    req = ctx.req
    v = Validator(req)
    guest_id = v.integer("id", "Гость", required=False, min_value=1, max_value=10**9)
    v.done()
    errors, values = {}, None

    if req.method == "POST":
        if req.get("action") == "anonymize":
            ctx.require("manager", "sysadmin")
            db.call(ctx.conn, "SELECT fn_guest_anonymize(%s)", (guest_id,))
            return redirect(html.url("guest.py", id=guest_id, msg="Персональные данные гостя обезличены"))
        params = forms.parse_guest(v)
        errors, values = v.errors, {k: req.get(k) for k in req.form}
        if not errors:
            new_id = db.call(ctx.conn, forms.GUEST_SAVE_SQL, [guest_id] + params)["guest_id"]
            if req.wants_json:
                return json_response({"ok": True, "guest_id": new_id})
            return redirect(html.url("guest.py", id=new_id, msg="Карточка гостя сохранена"))
        v.done() if req.wants_json else None

    g = None
    if guest_id:
        g = db.one(ctx.conn, "SELECT * FROM guest WHERE guest_id = %s", (guest_id,))
        if g is None:
            raise NotFound("Гость не найден")
    if req.wants_json:
        return json_response({"ok": True, "guest": g})

    title = f'Гость: {g["last_name"]} {g["first_name"]}' if g else "Новый гость"
    if g and g["is_anonymized"]:
        body = html.alert("Персональные данные гостя обезличены (БП-12)", "info")
    else:
        body = html.errors_box(errors) + html.form(
            html.url("guest.py", id=guest_id), forms.guest_fields(values or g, errors))
    if g:
        hist = db.rows(ctx.conn, "SELECT * FROM v_booking_list WHERE guest_id = %s ORDER BY check_in DESC", (guest_id,))
        body += "<h2>История проживаний</h2>" + html.table(
            ["Бронь", "Номер", "Заезд", "Выезд", "Статус", "Сумма"],
            [[html.link(html.url("booking.py", id=b["booking_id"]), f'№{b["booking_id"]}'), b["room_number"],
              html.dt(b["check_in"]), html.dt(b["check_out"]), html.badge("booking", b["status"]),
              html.money(b["total"])] for b in hist])
        if ctx.user["role"] in ("manager", "sysadmin") and not g["is_anonymized"]:
            body += "<h2>Обезличивание</h2>" + html.form(
                "guest.py", html.hidden("id", guest_id) + html.hidden("action", "anonymize"),
                submit="Обезличить персональные данные",
                confirm="Персональные данные будут необратимо удалены. Продолжить?")
    return ctx.page(title, body)


run(handler, roles=STAFF)
