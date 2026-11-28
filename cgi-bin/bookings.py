#!/usr/bin/env python3
"""Реестр бронирований с фильтрами (метод GET)."""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import json_response
from app.html import STAFF, esc
from app.validate import Validator
from app.web import run


def handler(ctx):
    req = ctx.req
    v = Validator(req)
    status = v.choice("status", "Статус", labels.BOOKING_STATUS, required=False)
    on_date = v.date("date", "Дата", required=False, min_value=date(2020, 1, 1),
                     max_value=date.today() + timedelta(days=1000))
    q = v.string("q", "Гость", required=False, max_len=60)
    errors = v.errors
    if errors:
        status = on_date = q = None

    data = db.rows(ctx.conn, """
        SELECT * FROM v_booking_list
         WHERE (%(st)s::booking_status IS NULL OR status = %(st)s::booking_status)
           AND (%(d)s::date IS NULL OR %(d)s::date >= check_in AND %(d)s::date < check_out)
           AND (%(q)s::text IS NULL OR guest_name ILIKE '%%' || %(q)s || '%%' OR room_number::text = %(q)s
                OR public_code = upper(%(q)s) OR phone LIKE '%%' || regexp_replace(%(q)s, '[^0-9]', '', 'g') || '%%'
                   AND length(regexp_replace(%(q)s, '[^0-9]', '', 'g')) >= 5)
         ORDER BY created_at DESC LIMIT 200""", {"st": status, "d": on_date, "q": q})
    if req.wants_json:
        return json_response({"ok": True, "bookings": data})

    form = html.form("bookings.py", (
        html.field("Статус", html.select("status", labels.BOOKING_STATUS, req.get("status"), empty="Все"), "status", errors)
        + html.field("Проживание на дату", html.input_("date", req.get("date"), "date"), "date", errors)
        + html.field("Гость, номер комнаты, код брони или телефон", html.input_("q", req.get("q"), maxlength=60, placeholder="Иванов / 105 / 08770E2B"), "q", errors)
    ), method="get", submit="Найти", cls="form form-inline")
    body = html.errors_box(errors) + form + html.table(
        ["№", "Код", "Гость", "Номер", "Заезд", "Выезд", "Канал", "Статус", "Сумма", "Остаток"],
        [[html.link(html.url("booking.py", id=b["booking_id"]), b["booking_id"]), f'<code>{esc(b["public_code"])}</code>', esc(b["guest_name"]),
          b["room_number"], html.dt(b["check_in"]), html.dt(b["check_out"]), esc(labels.CHANNEL[b["channel"]]),
          html.badge("booking", b["status"]), html.money(b["total"]), html.money(b["balance"])] for b in data])
    return ctx.page("Бронирования", body)


run(handler, roles=STAFF)
