#!/usr/bin/env python3
"""Касса службы приёма: открытие/закрытие кассовой смены, платежи смены, фискальные чеки."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import redirect
from app.html import STAFF, esc
from app.validate import Validator
from app.web import run


def handler(ctx):
    emp = ctx.user["employee_id"]
    if ctx.req.method == "POST":
        v = Validator(ctx.req)
        action = v.choice("action", "Действие", {"open", "close"})
        amount = v.decimal("amount", "Сумма в кассе", min_value=0, max_value=10_000_000)
        v.done()
        if action == "open":
            db.call(ctx.conn, "SELECT fn_cash_shift_open(%s, %s)", (emp, amount))
            msg = "Кассовая смена открыта"
        else:
            diff = db.call(ctx.conn, "SELECT fn_cash_shift_close(%s, %s) AS d", (emp, amount))["d"]
            msg = "Смена закрыта" + (", расхождений нет" if diff == 0 else f", расхождение {html.rub(diff)} (сообщено менеджеру)")
        return redirect(html.url("cash.py", msg=msg))

    shift = db.one(ctx.conn, "SELECT * FROM cash_shift WHERE employee_id = %s AND closed_at IS NULL", (emp,))
    body = ""
    if shift:
        pays = db.rows(ctx.conn, """SELECT p.*, r.receipt_number, b.booking_id, b.public_code FROM payment p
                                      JOIN fiscal_receipt r USING (payment_id) JOIN invoice i USING (invoice_id)
                                      JOIN booking b USING (booking_id)
                                     WHERE p.cash_shift_id = %s ORDER BY p.paid_at""", (shift["shift_id"],))
        cash = sum(p["amount"] for p in pays)
        body += html.kpis([("Смена открыта", html.dt(shift["opened_at"])), ("Остаток на начало", html.money(shift["opening_cash"])),
                           ("Наличные за смену", html.money(cash)), ("Должно быть в кассе", html.money(shift["opening_cash"] + cash))])
        body += "<h2>Закрытие смены</h2>" + html.form("cash.py", html.hidden("action", "close") + html.field(
            "Фактически в кассе, руб.", html.input_("amount", "", "number", step="0.01", min=0, required=True), "amount"),
            submit="Закрыть смену", cls="form panel", confirm="Закрыть кассовую смену?")
        body += "<h2>Наличные платежи смены</h2>" + html.table(
            ["Время", "Чек", "Бронь", "Сумма"],
            [[html.dt(p["paid_at"]), esc(p["receipt_number"]), html.link(html.url("booking.py", id=p["booking_id"]), p["public_code"]),
              html.money(p["amount"])] for p in pays], empty="Наличных платежей в смене нет")
    else:
        body += html.alert("Кассовая смена не открыта: наличные платежи не будут привязаны к смене", "info")
        body += html.form("cash.py", html.hidden("action", "open") + html.field(
            "Остаток в кассе на начало смены, руб.", html.input_("amount", "10000", "number", step="0.01", min=0, required=True),
            "amount"), submit="Открыть смену", cls="form panel")

    receipts = db.rows(ctx.conn, """SELECT r.*, p.method, b.booking_id, b.public_code FROM fiscal_receipt r
                                      JOIN payment p USING (payment_id) JOIN invoice i USING (invoice_id)
                                      JOIN booking b USING (booking_id)
                                     WHERE r.issued_at >= current_date ORDER BY r.issued_at DESC LIMIT 100""")
    body += "<h2>Фискальные чеки за сегодня</h2>" + html.table(
        ["Номер чека", "Время", "Вид", "Способ", "Бронь", "Сумма"],
        [[esc(r["receipt_number"]), html.dt(r["issued_at"]), "приход" if r["kind"] == "income" else "возврат",
          esc(labels.PAYMENT_METHOD[r["method"]]), html.link(html.url("booking.py", id=r["booking_id"]), r["public_code"]),
          html.money(r["total"])] for r in receipts], empty="Чеков сегодня нет")
    hist = db.rows(ctx.conn, """SELECT s.*, e.full_name FROM cash_shift s JOIN employee e USING (employee_id)
                                 WHERE s.closed_at IS NOT NULL ORDER BY s.closed_at DESC LIMIT 15""")
    body += "<h2>Закрытые смены</h2>" + html.table(
        ["Кассир", "Открыта", "Закрыта", "Ожидалось", "Фактически", "Расхождение"],
        [[esc(s["full_name"]), html.dt(s["opened_at"]), html.dt(s["closed_at"]), html.money(s["expected_cash"]),
          html.money(s["closing_cash"]), html.money(s["closing_cash"] - s["expected_cash"])] for s in hist],
        empty="Закрытых смен нет")
    return ctx.page("Касса", body)


run(handler, roles=STAFF)
