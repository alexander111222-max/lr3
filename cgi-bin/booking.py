#!/usr/bin/env python3
"""Карточка бронирования и операции над ней (метод POST, параметр action):
pay — приём платежа (ФТ-27, БП-5); cancel — отмена (ФТ-9, БП-7); checkin — заселение (ФТ-14, БП-8);
service — доп. услуга (ФТ-19); checkout — выселение (ФТ-16, БП-10); refund — возврат переплаты.
Счёт гостя (ФТ-26) и электронная регистрационная карта (ФТ-15) выводятся на странице."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import json_response, redirect
from app.html import STAFF, esc
from app.validate import Validator
from app.web import NotFound, run


def do_action(ctx, booking_id, action):
    v = Validator(ctx.req)
    emp = ctx.user["employee_id"]
    if action == "pay":
        amount = v.decimal("amount", "Сумма", min_value=0.01, max_value=10_000_000)
        method = v.choice("method", "Способ оплаты", labels.PAYMENT_METHOD)
        v.done()
        db.call(ctx.conn, "SELECT fn_payment_register(%s, %s, %s, %s)", (booking_id, amount, method, emp))
        return f"Платёж {html.rub(amount)} принят"
    if action == "refund":
        method = v.choice("method", "Способ возврата", labels.PAYMENT_METHOD)
        v.done()
        r = db.call(ctx.conn, "SELECT fn_payment_refund(%s, %s, %s) AS s", (booking_id, method, emp))
        return f"Возвращено гостю {html.rub(r['s'])}"
    if action == "cancel":
        r = db.call(ctx.conn, "SELECT fn_booking_cancel(%s, %s) AS p", (booking_id, emp))
        return "Бронь отменена" + (f", удержано {html.rub(r['p'])} (БП-7)" if r["p"] else " без удержания")
    if action == "checkin":
        db.call(ctx.conn, "SELECT fn_check_in(%s, %s)", (booking_id, emp))
        return "Гость заселён"
    if action == "service":
        services = {str(s["service_id"]) for s in db.rows(ctx.conn, "SELECT service_id FROM service WHERE is_active")}
        service_id = v.choice("service_id", "Услуга", services)
        qty = v.integer("quantity", "Количество", min_value=1, max_value=100)
        v.done()
        db.call(ctx.conn, "SELECT fn_service_add(%s, %s::smallint, %s, %s)", (booking_id, service_id, qty, emp))
        return "Услуга начислена на счёт гостя"
    if action == "checkout":
        r = db.call(ctx.conn, "SELECT fn_check_out(%s, %s) AS task", (booking_id, emp))
        return f"Гость выселен. Создано задание на уборку №{r['task']}"
    if action == "minibar":
        items = {str(m["item_id"]) for m in db.rows(ctx.conn, "SELECT item_id FROM minibar_item WHERE is_active")}
        item = v.choice("item_id", "Позиция мини-бара", items)
        qty = v.integer("quantity", "Количество", min_value=1, max_value=20)
        v.done()
        db.call(ctx.conn, "SELECT fn_minibar_charge(%s, %s::smallint, %s, %s)", (booking_id, item, qty, emp))
        return "Мини-бар начислен на счёт"
    if action == "add_guest":
        doc = v.string("doc_number", "Номер документа проживающего", max_len=20, min_len=5)
        v.done()
        g = db.one(ctx.conn, "SELECT guest_id FROM guest WHERE replace(doc_number, ' ', '') = replace(%s, ' ', '') "
                             "AND NOT is_anonymized", (doc,))
        if g is None:
            raise db.UserError("Гость с таким документом не найден — сначала заведите карточку в разделе «Гости»")
        db.call(ctx.conn, "SELECT fn_booking_add_guest(%s, %s)", (booking_id, g["guest_id"]))
        return "Проживающий добавлен в бронь"
    raise NotFound("Неизвестное действие")


def handler(ctx):
    v = Validator(ctx.req)
    booking_id = v.integer("id", "Бронь", min_value=1, max_value=10**12)
    v.done()

    if ctx.req.method == "POST":
        msg = do_action(ctx, booking_id, ctx.req.get("action"))
        if ctx.req.wants_json:
            return json_response({"ok": True, "message": msg})
        return redirect(html.url("booking.py", id=booking_id, msg=msg))

    b = db.one(ctx.conn, "SELECT * FROM v_booking_list WHERE booking_id = %s", (booking_id,))
    if b is None:
        raise NotFound("Бронирование не найдено")
    items = db.rows(ctx.conn, "SELECT * FROM invoice_item WHERE invoice_id = %s ORDER BY stay_date NULLS LAST, item_id",
                    (b["invoice_id"],))
    payments = db.rows(ctx.conn, "SELECT * FROM payment WHERE invoice_id = %s ORDER BY paid_at", (b["invoice_id"],))
    guest = db.one(ctx.conn, "SELECT * FROM guest WHERE guest_id = %s", (b["guest_id"],))
    if ctx.req.wants_json:
        return json_response({"ok": True, "booking": b, "items": items, "payments": payments})

    st = b["status"]
    body = '<div class="columns"><section>' + html.dl([
        ("Статус", html.badge("booking", st)),
        ("Гость", html.link(html.url("guest.py", id=b["guest_id"]), b["guest_name"])),
        ("Телефон", esc(b["phone"])),
        ("Номер", html.link(html.url("room.py", id=b["room_id"]), f'{b["room_number"]} ({b["category_name"]})')),
        ("Заезд — выезд", f'{html.dt(b["check_in"])} — {html.dt(b["check_out"])} ({b["nights"]} ноч.)'),
        ("Гостей", b["guests_count"]),
        ("Канал продажи", esc(labels.CHANNEL[b["channel"]])),
        ("Пожелания", esc(b["wishes"]) or "—"),
        ("Оформил", esc(b["employee_name"]) or "онлайн-канал"),
        ("Создана", html.dt(b["created_at"])),
    ]) + "</section>"

    # Счёт гостя
    rows = [[html.dt(i["stay_date"]) or html.dt(i["created_at"]), esc(labels.ITEM_KIND[i["kind"]]),
             esc(i["description"]), f'{i["quantity"].normalize():f}', html.money(i["price"]),
             f'<s>{html.money(i["amount"])}</s> сторно' if i["is_void"] else html.money(i["amount"])] for i in items]
    body += (f'<section class="invoice"><h2>Счёт №{b["invoice_id"]} {html.badge("invoice", b["invoice_status"])}</h2>'
             + html.table(["Дата", "Вид", "Начисление", "Кол-во", "Цена", "Сумма"], rows)
             + html.table(["Дата платежа", "Способ", "Сумма"],
                          [[html.dt(p["paid_at"]), esc(labels.PAYMENT_METHOD[p["method"]]), html.money(p["amount"])]
                           for p in payments], empty="Платежей нет")
             + html.dl([("Итого начислено", html.money(b["total"])), ("Оплачено", html.money(b["paid"])),
                        ("Остаток", f'<b class="balance">{html.money(b["balance"])}</b>')])
             + "</section></div>")

    # Доступные операции — в зависимости от состояния брони (диаграмма состояний ЛР1)
    act = ""

    def op(action, inner, submit, confirm=None):
        return html.form("booking.py", html.hidden("id", booking_id) + html.hidden("action", action) + inner,
                         submit=submit, cls="form form-inline op", confirm=confirm)

    methods = html.select("method", labels.PAYMENT_METHOD, "card")
    if b["balance"] > 0:
        default = b["first_night_cost"] if st == "created" and b["paid"] == 0 else b["balance"]
        act += op("pay", html.field("Сумма, руб.", html.input_("amount", min(default, b["balance"]), "number",
                                                                  step="0.01", min="0.01", max=b["balance"]), "amount")
                  + html.field("Способ", methods, "method"), "Принять оплату")
    if b["balance"] < 0 and st in ("completed", "cancelled", "annulled"):
        act += op("refund", html.field("Способ", methods, "method"), "Вернуть переплату")
    if st == "confirmed":
        act += op("checkin", "", "Заселить")
    if st in ("created", "confirmed"):
        act += op("cancel", "", "Отменить бронь", confirm="Отменить бронирование? При отмене менее чем за 24 часа "
                                                          "до заезда удерживается стоимость первых суток.")
    if st == "checked_in":
        services = {str(s["service_id"]): f'{s["name"]} — {s["price"]} руб.'
                    for s in db.rows(ctx.conn, "SELECT * FROM service WHERE is_active ORDER BY service_id")}
        act += op("service", html.field("Услуга", html.select("service_id", services), "service_id")
                  + html.field("Кол-во", html.input_("quantity", 1, "number", min=1, max=100), "quantity"),
                  "Начислить услугу")
        minibar = {str(m["item_id"]): f'{m["name"]} — {m["price"]} руб.'
                   for m in db.rows(ctx.conn, "SELECT * FROM minibar_item WHERE is_active ORDER BY name")}
        act += op("minibar", html.field("Мини-бар", html.select("item_id", minibar), "item_id")
                  + html.field("Кол-во", html.input_("quantity", 1, "number", min=1, max=20), "quantity"),
                  "Начислить мини-бар")
        act += op("checkout", "", "Выселить", confirm="Оформить выселение гостя?")
    if act:
        body += f'<section class="actions"><h2>Операции</h2>{act}</section>'

    # Проживающие, история состояний, фискальные чеки
    people = db.rows(ctx.conn, """SELECT g.guest_id, g.last_name || ' ' || g.first_name || coalesce(' ' || g.middle_name, '') AS name,
                                         g.doc_number, bg.is_main FROM booking_guest bg JOIN guest g USING (guest_id)
                                   WHERE bg.booking_id = %s ORDER BY bg.is_main DESC, name""", (booking_id,))
    hist = db.rows(ctx.conn, "SELECT * FROM booking_status_history WHERE booking_id = %s ORDER BY changed_at", (booking_id,))
    receipts = db.rows(ctx.conn, """SELECT r.* FROM fiscal_receipt r JOIN payment p USING (payment_id)
                                     WHERE p.invoice_id = %s ORDER BY r.issued_at""", (b["invoice_id"],))
    body += '<div class="columns"><section><h2>Проживающие</h2>' + html.table(
        ["ФИО", "Документ", ""], [[html.link(html.url("guest.py", id=p["guest_id"]), p["name"]), esc(p["doc_number"]),
                                   "основной" if p["is_main"] else ""] for p in people])
    if st in ("created", "confirmed", "checked_in") and len(people) < b["guests_count"]:
        body += op("add_guest", html.field("Документ проживающего", html.input_("doc_number", "", required=True,
                                                                                maxlength=20, placeholder="4010 123456"),
                                           "doc_number"), "Добавить")
    body += ('</section><section><h2>История брони</h2><ul class="timeline">' + "".join(
        f'<li><b>{esc(labels.BOOKING_STATUS[h["new_status"]])}</b> <span class="muted small">{html.dt(h["changed_at"])}'
        f' · {esc(h["changed_by"])}</span></li>' for h in hist) + "</ul>")
    if receipts:
        body += "<h2>Чеки</h2>" + html.table(["Чек", "Вид", "Сумма"], [
            [esc(r["receipt_number"]), "приход" if r["kind"] == "income" else "возврат", html.money(r["total"])]
            for r in receipts])
    body += f'<p class="muted small">Номер брони для гостя (сайт): <b>{esc(b["public_code"])}</b></p></section></div>'

    # Электронная регистрационная карта (ФТ-15)
    if st in ("checked_in", "completed") and guest and not guest["is_anonymized"]:
        body += '<section class="reg-card"><h2>Регистрационная карта гостя</h2>' + html.dl([
            ("ФИО", esc(b["guest_name"])), ("Дата рождения", html.dt(guest["birth_date"])),
            ("Документ", f'{esc(labels.DOC_TYPE[guest["doc_type"]])} {esc(guest["doc_number"])}, '
                         f'выдан {esc(guest["doc_issued_by"])} {html.dt(guest["doc_issue_date"])}'),
            ("Номер / период", f'{b["room_number"]}, {html.dt(b["check_in"])} — {html.dt(b["check_out"])}'),
        ]) + '<button type="button" class="print" data-print>Печать</button></section>'

    return ctx.page(f"Бронь №{booking_id}", body)


run(handler, roles=STAFF)
