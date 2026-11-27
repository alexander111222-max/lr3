#!/usr/bin/env python3
"""Главная страница: «шахматка» номерного фонда на сегодня (ФТ-3), заезды и выезды дня."""
import os
import sys
from collections import Counter
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import json_response
from app.html import STAFF, esc
from app.web import run


def handler(ctx):
    # регламентные операции: аннулирование неоплаченных броней, no-show, задания на уборку
    db.call(ctx.conn, "CALL sp_housekeeping()")
    category = ctx.req.get("category")
    rooms = db.rows(ctx.conn, "SELECT * FROM v_room_board WHERE (%s = '' OR category_id::text = %s) "
                              "ORDER BY floor, room_number", (category, category))
    if ctx.req.wants_json:
        return json_response({"ok": True, "date": date.today(), "rooms": rooms})

    counts = Counter(r["board_status"] for r in rooms)
    k = db.one(ctx.conn, """SELECT
        (SELECT count(*) FROM booking WHERE status = 'checked_in') AS inhouse,
        (SELECT count(*) FROM booking WHERE check_in = current_date AND status IN ('created', 'confirmed')) AS arrivals,
        (SELECT count(*) FROM booking WHERE check_out <= current_date AND status = 'checked_in') AS departures,
        (SELECT count(*) FROM booking WHERE status = 'created') AS unpaid,
        (SELECT count(*) FROM cleaning_task WHERE status <> 'done') AS tasks,
        (SELECT count(*) FROM maintenance_request WHERE status IN ('new', 'in_progress')) AS repairs,
        (SELECT coalesce(sum(amount), 0) FROM payment WHERE paid_at >= current_date) AS cash_today,
        (SELECT count(*) FROM room WHERE is_sellable) AS sellable""")
    occ = round(100 * k["inhouse"] / k["sellable"]) if k["sellable"] else 0
    kpi = html.kpis([("Загрузка сейчас", f"{occ}%"), ("Проживают", k["inhouse"]), ("Заезды сегодня", k["arrivals"]),
                     ("Выезды сегодня", k["departures"]), ("Ждут оплаты", k["unpaid"]),
                     ("Заданий на уборку", k["tasks"]), ("Заявок на ремонт", k["repairs"]),
                     ("Поступления сегодня", html.money(k["cash_today"]))])
    summary = "".join(f'<li class="badge room-{s}">{esc(labels.ROOM_STATUS[s])}: <b>{counts.get(s, 0)}</b></li>'
                      for s in labels.ROOM_STATUS)
    cats = {str(c["category_id"]): c["name"] for c in db.rows(ctx.conn, "SELECT * FROM room_category ORDER BY 1")}
    filt = html.form("index.py", html.select("category", cats, category, empty="Все категории"),
                     method="get", submit="Показать", cls="form form-inline")

    floors = {}
    for r in rooms:
        floors.setdefault(r["floor"], []).append(r)
    grid = ""
    for floor, items in sorted(floors.items(), reverse=True):
        cells = ""
        for r in items:
            href = html.url("booking.py", id=r["booking_id"]) if r["booking_id"] else html.url("room.py", id=r["room_id"])
            guest = f'<span class="guest">{esc(r["guest_name"])}</span>' if r["guest_name"] else ""
            cells += (f'<a class="room room-{esc(r["board_status"])}" href="{esc(href)}" '
                      f'title="{esc(r["category_name"])}: {esc(labels.ROOM_STATUS[r["board_status"]])}">'
                      f'<span class="num">{r["room_number"]}</span>'
                      f'<span class="cat">{esc(r["category_name"])}</span>'
                      f'<span class="st">{esc(labels.ROOM_STATUS[r["board_status"]])}</span>{guest}</a>')
        grid += f'<div class="floor"><div class="floor-no">{floor} этаж</div><div class="rooms">{cells}</div></div>'

    arrivals = db.rows(ctx.conn, "SELECT * FROM v_booking_list WHERE check_in = current_date "
                                 "AND status IN ('created','confirmed') ORDER BY room_number")
    departures = db.rows(ctx.conn, "SELECT * FROM v_booking_list WHERE check_out <= current_date "
                                   "AND status = 'checked_in' ORDER BY room_number")

    def blist(items):
        return html.table(["Бронь", "Номер", "Гость", "Статус", "Остаток"], [
            [html.link(html.url("booking.py", id=b["booking_id"]), f'№{b["booking_id"]}'), b["room_number"],
             esc(b["guest_name"]), html.badge("booking", b["status"]), html.money(b["balance"])] for b in items])

    body = kpi + (f'<section class="board panel">{filt}<ul class="legend">{summary}</ul>{grid}</section>'
            f'<div class="columns"><section><h2>Заезды сегодня</h2>{blist(arrivals)}</section>'
            f'<section><h2>Выезды сегодня</h2>{blist(departures)}</section></div>')
    return ctx.page(f"Номерной фонд на {date.today():%d.%m.%Y}", body)


run(handler, roles=STAFF)
