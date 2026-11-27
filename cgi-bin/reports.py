#!/usr/bin/env python3
"""Отчёты о загрузке, выручке и структуре продаж (ФТ-29) с выгрузкой в CSV (ФТ-31).
Данные читаются под ролью hotel_analyst (только чтение, без персональных данных)."""
import csv
import io
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, forms, html, labels
from app.cgi_io import Response, json_response
from app.html import esc
from app.web import run

HEAD_OCC = ["Категория", "Номеров", "Номеро-ночей", "Продано", "Загрузка, %", "ADR, руб.", "Выручка (проживание)",
            "Выручка (прочее)"]
HEAD_CH = ["Канал", "Броней", "Отменено", "Ночей", "Выручка"]


def handler(ctx):
    d1, d2, v = forms.report_period(ctx.req)
    v.done()
    rconn = db.connect("report")          # отдельное подключение с правами только на чтение
    try:
        occ = db.rows(rconn, "SELECT * FROM fn_report_occupancy(%s, %s)", (d1, d2))
        ch = db.rows(rconn, "SELECT * FROM fn_report_channels(%s, %s)", (d1, d2))
        who = db.one(rconn, "SELECT current_user AS u")["u"]
    finally:
        rconn.close()

    fmt = ctx.req.get("format")
    if fmt == "json":
        return json_response({"ok": True, "from": d1, "to": d2, "occupancy": occ, "channels": ch})
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow([f"Отчёт о загрузке {d1:%d.%m.%Y}–{d2:%d.%m.%Y}"])
        w.writerow(HEAD_OCC)
        for r in occ:
            w.writerow([str(x if x is not None else "").replace(".", ",") for x in r.values()])
        w.writerow([])
        w.writerow(HEAD_CH)
        for r in ch:
            w.writerow([labels.CHANNEL[r["channel"]]] + [str(x if x is not None else "").replace(".", ",")
                                                         for x in list(r.values())[1:]])
        return Response("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8",
                        headers=[("Content-Disposition", f'attachment; filename="report_{d1}_{d2}.csv"')])

    tot_rooms = sum(r["rooms_count"] for r in occ)
    tot_sold = sum(r["nights_sold"] for r in occ)
    tot_avail = sum(r["nights_available"] for r in occ)
    tot_rev = sum(r["revenue_accommodation"] + r["revenue_other"] for r in occ)
    form = html.errors_box(v.errors) + html.form("reports.py", (
        html.field("С", html.input_("from", d1, "date"), "from")
        + html.field("По", html.input_("to", d2, "date"), "to")), method="get", submit="Сформировать",
        cls="form form-inline")
    body = form + html.dl([
        ("Период", f"{html.dt(d1)} — {html.dt(d2)} ({(d2 - d1).days + 1} сут.)"),
        ("Номерной фонд", f"{tot_rooms} номеров"),
        ("Средняя загрузка", f"{(100 * tot_sold / tot_avail if tot_avail else 0):.1f} %"),
        ("Выручка всего", html.money(tot_rev)),
        ("Роль СУБД отчёта", esc(who)),
    ])
    body += "<h2>Загрузка и выручка по категориям</h2>" + html.table(HEAD_OCC, [
        [esc(r["category_name"]), r["rooms_count"], r["nights_available"], r["nights_sold"],
         r["occupancy_pct"] or 0, html.money(r["adr"]) or "—", html.money(r["revenue_accommodation"]),
         html.money(r["revenue_other"])] for r in occ])
    body += (f'<h2>Загрузка по дням</h2><figure class="chart">'
             f'<img src="{esc(html.url("chart.py", **{"from": d1, "to": d2}))}" alt="Загрузка номерного фонда по дням">'
             f'</figure>')
    body += "<h2>Структура продаж по каналам (по дате создания брони)</h2>" + html.table(HEAD_CH, [
        [esc(labels.CHANNEL[r["channel"]]), r["bookings"], r["cancelled"], r["nights"] or 0, html.money(r["revenue"])]
        for r in ch])
    body += "<p>" + html.link(html.url("reports.py", **{"from": d1, "to": d2, "format": "csv"}),
                              "Выгрузить в CSV", "btn") + "</p>"
    return ctx.page("Отчёты", body)


run(handler, roles=("manager", "sysadmin"))
