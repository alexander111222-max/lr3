#!/usr/bin/env python3
"""Тарифы и акции (менеджер): тарифы категорий, сезоны, промокоды, квоты каналов продаж,
дополнительные услуги, мини-бар, удобства категорий."""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import crud, db, html, labels
from app.cgi_io import redirect
from app.crud import Crud, Field
from app.html import MGMT
from app.web import NotFound, run


def categories(conn):
    return {c["category_id"]: c["name"] for c in db.rows(conn, "SELECT * FROM room_category ORDER BY 1")}


def seasons(conn):
    return {s["season_id"]: s["name"] for s in db.rows(conn, "SELECT * FROM season ORDER BY date_from")}


SECTIONS = [
    Crud("tariffs", "Тарифы", "tariff", "tariff_id", [
        Field("category_id", "Категория", "choice", options=categories),
        Field("name", "Наименование", max_len=60),
        Field("price_per_night", "Цена за сутки, руб.", "dec", min_value=2500, max_value=25000),
        Field("valid_from", "Действует с", "date"),
        Field("valid_to", "по", "date"),
        Field("season_id", "Сезон", "choice", required=False, options=seasons),
    ], order="valid_from, category_id", where="valid_to >= current_date - 31"),
    Crud("seasons", "Сезоны", "season", "season_id", [
        Field("name", "Сезон", max_len=40), Field("date_from", "С", "date"), Field("date_to", "По", "date"),
        Field("coefficient", "Коэффициент", "dec", min_value=0.5, max_value=3),
    ], order="date_from"),
    Crud("promo", "Промокоды", "promo_code", "promo_id", [
        Field("code", "Код", max_len=20, pattern=r"[A-Z0-9]{4,20}"),
        Field("discount_pct", "Скидка, %", "dec", min_value=1, max_value=50),
        Field("valid_from", "Заезд с", "date"), Field("valid_to", "по", "date"),
        Field("max_uses", "Лимит", "int", min_value=1, max_value=100000),
        Field("used_count", "Использовано", "int", edit=False),
        Field("is_active", "Активен", "bool", required=False),
        Field("description", "Описание", required=False, max_len=200),
    ], order="valid_to DESC"),
    Crud("quotas", "Квоты каналов", "channel_quota", "quota_date", [
        Field("channel", "Канал", "choice", options=labels.CHANNEL),
        Field("category_id", "Категория", "choice", options=categories),
        Field("quota_date", "Дата", "date"),
        Field("rooms", "Номеров", "int", min_value=0, max_value=200),
    ], order="quota_date, channel, category_id", where="quota_date >= current_date", limit=200),
    Crud("services", "Услуги", "service", "service_id", [
        Field("name", "Услуга", max_len=80), Field("price", "Цена, руб.", "dec", min_value=0, max_value=1000000),
        Field("included_in_tariff", "Включена в тариф", "bool", required=False),
        Field("is_active", "Оказывается", "bool", required=False),
    ]),
    Crud("minibar", "Мини-бар", "minibar_item", "item_id", [
        Field("name", "Позиция", max_len=60), Field("price", "Цена, руб.", "dec", min_value=1, max_value=100000),
        Field("is_active", "В продаже", "bool", required=False),
    ]),
    Crud("amenities", "Удобства", "amenity", "amenity_id", [
        Field("name", "Удобство", max_len=60), Field("icon", "Значок", max_len=30, pattern=r"[a-z_]+"),
    ], order="name"),
]
BY_TAB = {s.tab: s for s in SECTIONS}


def handler(ctx):
    tab = ctx.req.get("tab") or "tariffs"
    sec = BY_TAB.get(tab)
    if sec is None:
        raise NotFound("Раздел не найден")
    if ctx.req.method == "POST":
        if tab == "quotas":                 # у квоты составной ключ — только добавление/замена
            from app.validate import Validator
            v = Validator(ctx.req)
            vals = [f.parse(v, ctx.conn) for f in sec.fields]
            v.done()
            with db.atomic(ctx.conn):
                ctx.conn.execute("""INSERT INTO channel_quota (channel, category_id, quota_date, rooms) VALUES (%s,%s,%s,%s)
                                    ON CONFLICT (channel, category_id, quota_date) DO NOTHING""", vals)
            msg = "Квота добавлена"
        else:
            msg = sec.handle(ctx, "pricing.py")
        return redirect(html.url("pricing.py", tab=tab, msg=msg))

    body = crud.tabs("pricing.py", [(s.tab, s.title) for s in SECTIONS], tab)
    if tab == "promo":
        stats = db.rows(ctx.conn, """SELECT p.code, count(r.*) AS uses, coalesce(sum(r.discount_amount), 0) AS discount
                                       FROM promo_code p LEFT JOIN promo_redemption r USING (promo_id) GROUP BY p.code ORDER BY 2 DESC""")
        body += html.kpis([(f"Промокод {s['code']}: применений {s['uses']}", html.money(s["discount"])) for s in stats])
    if tab == "tariffs":
        body += html.alert("Тарифы одной категории не могут пересекаться по датам (ограничение EXCLUDE в СУБД). "
                           "Изменение тарифа не меняет стоимость уже подтверждённых броней (БП-11).", "info")
    body += sec.render(ctx, "pricing.py", editable=tab != "quotas")
    if tab == "quotas":
        inner = html.hidden("tab", "quotas") + "".join(html.field(f.label, f.control(None, ctx.conn), f.name)
                                                       for f in sec.fields)
        body += '<div class="panel"><h3>Новая квота</h3>' + html.form("pricing.py", inner, cls="form grid-form") + "</div>"
    return ctx.page("Тарифы и акции", body)


run(handler, roles=MGMT)
