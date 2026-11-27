#!/usr/bin/env python3
"""Оформление бронирования (ФТ-7, ФТ-13): выбор существующего гостя или ввод новой карточки,
создание брони и счёта одной транзакцией."""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, forms, html, labels
from app.cgi_io import json_response, redirect
from app.html import STAFF, esc
from app.validate import Validator
from app.web import NotFound, run


def find_guests(conn, q):
    if not q or len(q) < 2:
        return []
    digits = "".join(ch for ch in q if ch.isdigit())
    return db.rows(conn, """
        SELECT guest_id, last_name || ' ' || first_name || coalesce(' ' || middle_name, '') AS name,
               phone, doc_number, loyalty
          FROM guest
         WHERE NOT is_anonymized
           AND (lower(last_name) LIKE lower(%s) || '%%'
                OR (%s <> '' AND (replace(doc_number, ' ', '') LIKE %s || '%%' OR phone LIKE '%%' || %s || '%%')))
         ORDER BY last_name, first_name LIMIT 20""", (q, digits, digits, digits))


def handler(ctx):
    req = ctx.req
    today = date.today()
    v = Validator(req)
    room_id = v.integer("room_id", "Номер", min_value=1, max_value=10**6)
    ci = v.date("check_in", "Дата заезда", min_value=today, max_value=today + timedelta(days=730))
    co = v.date("check_out", "Дата выезда", min_value=today + timedelta(days=1))
    guests = v.integer("guests", "Число гостей", min_value=1, max_value=4)
    if ci and co:
        v.check(co > ci, "check_out", "Дата выезда должна быть позже даты заезда (БП-3)")
    v.done()                                  # параметры брони обязательны и для GET, и для POST

    room = db.one(ctx.conn, "SELECT * FROM v_room_board WHERE room_id = %s", (room_id,))
    if room is None:
        raise NotFound("Номер не найден")

    errors, values = {}, {k: req.get(k) for k in req.form}
    if req.method == "POST":
        guest_id = v.integer("guest_id", "Гость", required=False, min_value=1, max_value=10**9)
        channel = v.choice("channel", "Канал продажи", labels.CHANNEL)
        wishes = v.string("wishes", "Пожелания", required=False, max_len=500)
        guest_params = None if guest_id else forms.parse_guest(v)
        errors = v.errors
        if not errors:
            with db.atomic(ctx.conn):        # гость и бронь создаются в одной транзакции
                if guest_id is None:
                    guest_id = db.one(ctx.conn, forms.GUEST_SAVE_SQL, [None] + guest_params)["guest_id"]
                booking_id = db.one(ctx.conn, "SELECT fn_booking_create(%s, %s, %s, %s, %s::smallint, %s, %s, %s) AS id",
                                    (guest_id, room_id, ci, co, guests, channel, wishes,
                                     ctx.user["employee_id"]))["id"]
            if req.wants_json:
                return json_response({"ok": True, "booking_id": booking_id}, "201 Created")
            return redirect(html.url("booking.py", id=booking_id,
                                     msg=f"Бронь №{booking_id} создана. Для подтверждения внесите оплату первых суток (БП-5)"))

    q = req.get("q")
    found = find_guests(ctx.conn, q)
    params = html.hidden("room_id", room_id) + html.hidden("check_in", ci) + html.hidden("check_out", co) \
        + html.hidden("guests", guests)

    head = html.dl([("Номер", f'{room["room_number"]} ({esc(room["category_name"])})'),
                    ("Период", f"{html.dt(ci)} — {html.dt(co)}, ночей: {(co - ci).days}"),
                    ("Гостей", guests)])
    search = html.form("booking_new.py", params + html.field(
        "Найти гостя (фамилия, телефон или номер документа)", html.input_("q", q, minlength=2), "q"),
        method="get", submit="Найти", cls="form form-inline")

    choose = ""
    if found:
        rows = "".join(
            f'<label class="choice"><input type="radio" name="guest_id" value="{g["guest_id"]}"> '
            f'{esc(g["name"])}, {esc(g["phone"])}, док. {esc(g["doc_number"])} '
            f'({esc(labels.LOYALTY[g["loyalty"]])})</label>' for g in found)
        choose = f'<fieldset><legend>Найденные гости</legend>{rows}' \
                 f'<label class="choice"><input type="radio" name="guest_id" value="" checked> Новый гость</label></fieldset>'
    elif q:
        choose = html.alert("Гости не найдены — заполните карточку нового гостя", "info")

    main = html.form("booking_new.py", (
        params + choose + forms.guest_fields(values, errors, required=not found)
        + html.field("Канал продажи", html.select("channel", labels.CHANNEL, values.get("channel") or "front_desk"),
                     "channel", errors)
        + html.field("Пожелания гостя", f'<textarea name="wishes" id="f-wishes" maxlength="500">'
                                        f'{esc(values.get("wishes"))}</textarea>', "wishes", errors)
    ), submit="Создать бронь")
    return ctx.page("Новое бронирование", head + html.errors_box(errors) + search + main)


run(handler, roles=STAFF)
