#!/usr/bin/env python3
"""Карточка номера: состояние, ближайшие брони, вывод из эксплуатации / возврат (ФТ-5)."""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import redirect
from app.html import STAFF, esc
from app.validate import Validator
from app.web import NotFound, run

MANAGERS = ("manager", "sysadmin")


def handler(ctx):
    v = Validator(ctx.req)
    room_id = v.integer("id", "Номер", min_value=1, max_value=10**6)
    v.done()

    if ctx.req.method == "POST":
        ctx.require(*MANAGERS)
        action = ctx.req.get("action")
        if action == "ooo":
            reason = v.string("reason", "Причина", max_len=200, min_len=3)
            until = v.date("until", "Дата возврата", required=False, min_value=date.today(),
                           max_value=date.today() + timedelta(days=365))
            v.done()
            db.call(ctx.conn, "SELECT fn_room_out_of_order(%s, %s, %s)", (room_id, reason, until))
            msg = "Номер выведен из эксплуатации"
        elif action == "return":
            db.call(ctx.conn, "SELECT fn_room_return(%s)", (room_id,))
            msg = "Номер возвращён в эксплуатацию, создано задание на генеральную уборку"
        else:
            raise NotFound("Неизвестное действие")
        return redirect(html.url("room.py", id=room_id, msg=msg))

    r = db.one(ctx.conn, "SELECT * FROM v_room_board WHERE room_id = %s", (room_id,))
    if r is None:
        raise NotFound("Номер не найден")
    bookings = db.rows(ctx.conn, "SELECT * FROM v_booking_list WHERE room_id = %s AND check_out >= current_date - 30 "
                                 "ORDER BY check_in DESC LIMIT 20", (room_id,))
    body = html.dl([
        ("Категория", esc(r["category_name"])),
        ("Этаж", r["floor"]),
        ("Состояние", html.badge("room", r["board_status"])),
        ("Причина", esc(r["ooo_reason"]) or "—"),
        ("Вернуть в эксплуатацию", html.dt(r["ooo_until"]) or "—"),
    ])
    body += "<h2>Бронирования</h2>" + html.table(
        ["Бронь", "Гость", "Заезд", "Выезд", "Статус"],
        [[html.link(html.url("booking.py", id=b["booking_id"]), f'№{b["booking_id"]}'), esc(b["guest_name"]),
          html.dt(b["check_in"]), html.dt(b["check_out"]), html.badge("booking", b["status"])] for b in bookings])

    if ctx.user["role"] in MANAGERS:
        if r["status"] == "out_of_order":
            body += "<h2>Возврат в эксплуатацию</h2>" + html.form(
                "room.py", html.hidden("id", room_id) + html.hidden("action", "return"), submit="Вернуть")
        elif r["status"] != "occupied":
            body += "<h2>Вывод из эксплуатации</h2>" + html.form("room.py", (
                html.hidden("id", room_id) + html.hidden("action", "ooo")
                + html.field("Причина", html.input_("reason", required=True, maxlength=200), "reason")
                + html.field("Плановая дата возврата", html.input_("until", "", "date", min=date.today()), "until")
            ), submit="Вывести из эксплуатации")
    return ctx.page(f"Номер {r['room_number']}", body)


run(handler, roles=STAFF)
