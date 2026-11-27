#!/usr/bin/env python3
"""Список гостей с поиском по фамилии, телефону или номеру документа (ФТ-13)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import json_response
from app.html import STAFF, esc
from app.web import run


def handler(ctx):
    q = ctx.req.get("q")[:60]
    digits = "".join(ch for ch in q if ch.isdigit())
    data = db.rows(ctx.conn, """
        SELECT g.*, (SELECT count(*) FROM booking b WHERE b.guest_id = g.guest_id) AS bookings
          FROM guest g
         WHERE %(q)s = '' OR lower(g.last_name) LIKE lower(%(q)s) || '%%'
               OR (%(d)s <> '' AND (replace(g.doc_number, ' ', '') LIKE %(d)s || '%%' OR g.phone LIKE '%%' || %(d)s || '%%'))
         ORDER BY g.is_anonymized, g.last_name, g.first_name LIMIT 200""", {"q": q, "d": digits})
    if ctx.req.wants_json:
        return json_response({"ok": True, "guests": data})
    form = html.form("guests.py", html.field("Фамилия, телефон или документ", html.input_("q", q, maxlength=60), "q"),
                     method="get", submit="Найти", cls="form form-inline")
    body = form + f'<p>{html.link("guest.py", "+ Новый гость", "btn")}</p>' + html.table(
        ["№", "ФИО", "Телефон", "Документ", "Лояльность", "Броней"],
        [[g["guest_id"], html.link(html.url("guest.py", id=g["guest_id"]),
                                   f'{g["last_name"]} {g["first_name"]} {g["middle_name"] or ""}'),
          esc(g["phone"]), esc(g["doc_number"]), esc(labels.LOYALTY[g["loyalty"]]), g["bookings"]] for g in data])
    return ctx.page("Гости", body)


run(handler, roles=STAFF)
