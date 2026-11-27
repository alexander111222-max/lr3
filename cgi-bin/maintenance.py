#!/usr/bin/env python3
"""Заявки на ремонт: создаёт любой сотрудник; инженер принимает в работу и закрывает.
При блокировке номера он выводится из эксплуатации, после выполнения — возвращается с генеральной уборкой."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import json_response, redirect
from app.html import ALL, esc
from app.validate import Validator
from app.web import Forbidden, NotFound, run

FIXERS = ("engineer", "manager", "sysadmin")


def handler(ctx):
    req, conn, u = ctx.req, ctx.conn, ctx.user
    if req.method == "POST":
        v = Validator(req)
        if req.get("action") == "create":
            num = v.integer("room_number", "Номер комнаты", required=False, min_value=101, max_value=912)
            location = v.string("location", "Место", required=False, max_len=100)
            desc = v.string("description", "Описание неисправности", max_len=500, min_len=5)
            prio = v.choice("priority", "Приоритет", labels.PRIORITY)
            block = req.get("block") == "1"
            v.check(num or location, "location", "Укажите номер комнаты или место")
            v.done()
            room = None
            if num:
                r = db.one(conn, "SELECT room_id FROM room WHERE room_number = %s", (num,))
                if r is None:
                    raise NotFound("Номер не найден")
                room = r["room_id"]
            rid = db.call(conn, "SELECT fn_maintenance_create(%s, %s, %s, %s, %s, %s) AS id",
                          (room, location, desc, prio, u["employee_id"], block))["id"]
            msg = f"Заявка №{rid} создана, инженеры уведомлены"
        else:
            if u["role"] not in FIXERS:
                raise Forbidden()
            rid = v.integer("request_id", "Заявка", min_value=1, max_value=10**9)
            status = v.choice("status", "Статус", labels.REQUEST_STATUS)
            resolution = v.string("resolution", "Результат", required=False, max_len=500)
            v.done()
            assignee = u["employee_id"] if u["role"] == "engineer" else None
            db.call(conn, "SELECT fn_maintenance_update(%s, %s, %s, %s)", (rid, status, assignee, resolution))
            msg = f"Заявка №{rid}: {labels.REQUEST_STATUS[status].lower()}"
        if req.wants_json:
            return json_response({"ok": True, "message": msg})
        return redirect(html.url("maintenance.py", msg=msg))

    sel = """SELECT m.*, r.room_number, rep.full_name AS reporter, asg.full_name AS assignee
               FROM maintenance_request m LEFT JOIN room r USING (room_id)
               LEFT JOIN employee rep ON rep.employee_id = m.reported_by
               LEFT JOIN employee asg ON asg.employee_id = m.assigned_to"""
    active = db.rows(conn, sel + """ WHERE m.status IN ('new', 'in_progress')
        ORDER BY array_position(ARRAY['urgent','high','normal','low']::priority_level[], m.priority), m.created_at""")
    closed = db.rows(conn, sel + " WHERE m.status IN ('done', 'rejected') ORDER BY m.resolved_at DESC LIMIT 20")
    if req.wants_json:
        return json_response({"ok": True, "active": active})

    def update_form(m):
        if u["role"] not in FIXERS:
            return ""
        opts = {"in_progress": "В работу", "done": "Выполнена", "rejected": "Отклонить"}
        return html.form("maintenance.py", html.hidden("request_id", m["request_id"])
                         + html.select("status", opts, "done" if m["status"] == "in_progress" else "in_progress")
                         + html.input_("resolution", "", placeholder="Что сделано", maxlength=500),
                         submit="Сохранить", cls="form-inline op")

    body = html.kpis([("Активных заявок", len(active)),
                      ("Срочных", sum(1 for m in active if m["priority"] in ("urgent", "high"))),
                      ("Номеров заблокировано", sum(1 for m in active if m["room_blocked"]))])
    body += '<div class="panel"><h3>Новая заявка</h3>' + html.form("maintenance.py", (
        html.hidden("action", "create")
        + html.field("Номер комнаты", html.input_("room_number", req.get("room"), "number", min=101, max=912), "room_number")
        + html.field("или место", html.input_("location", "", maxlength=100, placeholder="Лифт, холл…"), "location")
        + html.field("Неисправность", html.input_("description", "", required=True, maxlength=500, size=40), "description")
        + html.field("Приоритет", html.select("priority", labels.PRIORITY, "normal"), "priority")
        + html.field("Снять номер с продажи", '<input type="checkbox" name="block" value="1" id="f-block">', "block")
    ), submit="Создать заявку") + "</div>"
    body += "<h2>Активные заявки</h2>" + html.table(
        ["№", "Приоритет", "Где", "Неисправность", "Статус", "Создал", "Исполнитель", "Создана", "Действие"],
        [[m["request_id"], html.badge("prio", m["priority"]),
          (f'Номер {m["room_number"]}' if m["room_number"] else esc(m["location"])) + (" 🔒" if m["room_blocked"] else ""),
          esc(m["description"]), html.badge("req", m["status"]), esc(m["reporter"]), esc(m["assignee"]) or "—",
          html.dt(m["created_at"]), update_form(m)] for m in active], empty="Активных заявок нет")
    body += "<h2>Закрытые заявки</h2>" + html.table(
        ["№", "Где", "Неисправность", "Статус", "Результат", "Исполнитель", "Закрыта"],
        [[m["request_id"], f'Номер {m["room_number"]}' if m["room_number"] else esc(m["location"]), esc(m["description"]),
          html.badge("req", m["status"]), esc(m["resolution"]), esc(m["assignee"]) or "—", html.dt(m["resolved_at"])]
         for m in closed])
    return ctx.page("Заявки на ремонт", body)


run(handler, roles=ALL)
