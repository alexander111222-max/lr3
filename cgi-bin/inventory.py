#!/usr/bin/env python3
"""Склад расходных материалов: остатки, приход и списание, журнал движения.
Расход на выездную и генеральную уборку списывается автоматически триггером СУБД."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import crud, db, html
from app.cgi_io import redirect
from app.crud import Crud, Field
from app.html import MGMT, esc
from app.validate import Validator
from app.web import run

ITEMS = Crud("items", "Номенклатура", "inventory_item", "item_id", [
    Field("name", "Наименование", max_len=80),
    Field("unit", "Ед.", max_len=10),
    Field("min_quantity", "Мин. остаток", "dec", min_value=0, max_value=100000),
    Field("per_cleaning", "Расход на уборку", "dec", min_value=0, max_value=100),
    Field("quantity", "Остаток", "dec", show=True, edit=False),
], order="name")


def handler(ctx):
    req, conn = ctx.req, ctx.conn
    if req.method == "POST":
        if req.get("tab") == "items":
            ctx.require(*MGMT)
            msg = ITEMS.handle(ctx, "inventory.py")
            return redirect(html.url("inventory.py", tab="items", msg=msg))
        v = Validator(req)
        item = v.integer("item_id", "Позиция", min_value=1, max_value=32000)
        kind = v.choice("kind", "Операция", {"in", "out"})
        qty = v.decimal("qty", "Количество", min_value=0.01, max_value=100000)
        reason = v.string("reason", "Основание", max_len=100, min_len=3)
        v.done()
        if kind == "in":
            ctx.require(*MGMT)
        db.call(conn, "SELECT fn_inventory_move(%s::smallint, %s, %s, %s)",
                (item, qty if kind == "in" else -qty, reason, ctx.user["employee_id"]))
        return redirect(html.url("inventory.py", msg="Движение по складу проведено"))

    tab = req.get("tab") or "stock"
    body = crud.tabs("inventory.py", [("stock", "Остатки и движение")] +
                     ([("items", "Номенклатура")] if ctx.user["role"] in MGMT else []), tab)
    if tab == "items" and ctx.user["role"] in MGMT:
        return ctx.page("Склад", body + ITEMS.render(ctx, "inventory.py"))

    items = db.rows(conn, "SELECT * FROM inventory_item ORDER BY name")
    low = [i for i in items if i["quantity"] < i["min_quantity"]]
    body += html.kpis([("Позиций", len(items)), ("Ниже минимума", len(low)),
                       ("Движений за 7 дней", db.one(conn, "SELECT count(*) n FROM inventory_movement "
                                                            "WHERE created_at > now() - interval '7 days'")["n"])])
    if low:
        body += html.alert("Требуется закупка: " + ", ".join(i["name"] for i in low))
    body += html.table(["Наименование", "Остаток", "Минимум", "Расход на уборку", "Состояние"],
                       [[esc(i["name"]), f'{i["quantity"]:g} {esc(i["unit"])}', f'{i["min_quantity"]:g}',
                         f'{i["per_cleaning"]:g}',
                         '<span class="badge req-rejected">мало</span>' if i in low else '<span class="badge req-done">норма</span>']
                        for i in items])
    kinds = {"out": "Списание (выдача на этаж)"} | ({"in": "Приход (поставка)"} if ctx.user["role"] in MGMT else {})
    body += '<div class="panel"><h3>Движение по складу</h3>' + html.form("inventory.py", (
        html.field("Позиция", html.select("item_id", {str(i["item_id"]): i["name"] for i in items}), "item_id")
        + html.field("Операция", html.select("kind", kinds), "kind")
        + html.field("Количество", html.input_("qty", "", "number", step="0.01", min="0.01", required=True), "qty")
        + html.field("Основание", html.input_("reason", "", required=True, maxlength=100), "reason")
    ), submit="Провести") + "</div>"
    moves = db.rows(conn, """SELECT m.*, i.name, i.unit, e.full_name FROM inventory_movement m
                               JOIN inventory_item i USING (item_id) LEFT JOIN employee e USING (employee_id)
                              ORDER BY m.created_at DESC LIMIT 40""")
    body += "<h2>Журнал движения</h2>" + html.table(
        ["Время", "Позиция", "Изменение", "Основание", "Сотрудник"],
        [[html.dt(m["created_at"]), esc(m["name"]), f'{m["delta"]:+g} {esc(m["unit"])}', esc(m["reason"]),
          esc(m["full_name"]) or "—"] for m in moves])
    return ctx.page("Склад", body)


run(handler, roles=("maid", "manager", "sysadmin"))
