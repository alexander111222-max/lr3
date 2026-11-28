#!/usr/bin/env python3
"""Задания на уборку (ФТ-20..ФТ-22). Горничная видит свои задания и задания своих этажей,
отмечает начало и завершение уборки; администратор приёма и менеджер — все задания и назначение."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import json_response, redirect
from app.html import esc
from app.validate import Validator
from app.web import NotFound, run


def handler(ctx):
    user, req = ctx.user, ctx.req
    is_maid = user["role"] == "maid"

    if req.method == "POST":
        v = Validator(req)
        task_id = v.integer("task_id", "Задание", min_value=1, max_value=10**12)
        action = v.choice("action", "Действие", {"start", "finish", "assign"})
        if action == "assign":
            maid_id = v.integer("maid_id", "Горничная", min_value=1, max_value=10**9)
        v.done()
        if action == "start":
            db.call(ctx.conn, "SELECT fn_cleaning_start(%s, %s)", (task_id, user["employee_id"]))
            msg = "Уборка начата"
        elif action == "finish":
            items = [int(x) for x in req.getlist("item") if x.isdigit() and len(x) < 6]
            with db.atomic(ctx.conn):          # чек-лист и завершение — одна транзакция
                ctx.conn.execute("SELECT fn_cleaning_check(%s, %s::smallint[], %s)", (task_id, items, user["employee_id"]))
                ctx.conn.execute("SELECT fn_cleaning_finish(%s, %s)", (task_id, user["employee_id"]))
            msg = "Уборка завершена, номер свободен"
        else:
            if is_maid:
                raise NotFound("Назначение заданий недоступно")
            db.call(ctx.conn, "SELECT fn_cleaning_assign(%s, %s)", (task_id, maid_id))
            msg = "Исполнитель назначен"
        if req.wants_json:
            return json_response({"ok": True, "message": msg})
        return redirect(html.url("cleaning.py", msg=msg))

    if is_maid:
        tasks = db.rows(ctx.conn, """
            SELECT * FROM v_cleaning_tasks
             WHERE (employee_id = %(e)s OR (employee_id IS NULL AND floor = ANY(%(f)s)))
               AND (status <> 'done' OR finished_at >= current_date)
             ORDER BY array_position(ARRAY['in_progress','new','done']::task_status[], status), floor, room_number""", {"e": user["employee_id"], "f": user["floors"] or []})
    else:
        tasks = db.rows(ctx.conn, "SELECT * FROM v_cleaning_tasks WHERE status <> 'done' OR finished_at >= current_date "
                                  "ORDER BY array_position(ARRAY['in_progress','new','done']::task_status[], status), floor, room_number")
    if req.wants_json:
        return json_response({"ok": True, "tasks": tasks})

    maids = {str(m["employee_id"]): f'{m["full_name"]} (эт. {",".join(map(str, m["floors"] or []))})'
             for m in db.rows(ctx.conn, "SELECT employee_id, full_name, floors FROM employee "
                                        "WHERE role = 'maid' AND is_active ORDER BY full_name")}

    checklist = {}
    for c in db.rows(ctx.conn, "SELECT * FROM cleaning_checklist_item ORDER BY sort_order"):
        checklist.setdefault(c["type"], []).append(c)

    def actions(t):
        base = html.hidden("task_id", t["task_id"])
        out = ""
        if t["status"] == "new" and (t["employee_id"] in (None, user["employee_id"])) and is_maid:
            out += html.form("cleaning.py", base + html.hidden("action", "start"), submit="Начать", cls="form-inline op")
        if t["status"] == "in_progress" and t["employee_id"] == user["employee_id"]:
            checks = "".join(f'<label><input type="checkbox" name="item" value="{c["item_id"]}" required> {esc(c["name"])}</label>'
                             for c in checklist.get(t["type"], []))
            out += html.form("cleaning.py", base + html.hidden("action", "finish")
                             + f'<div class="checklist">{checks}</div>', submit="Завершить уборку", cls="op op-col")
        if not is_maid and t["status"] != "done":
            out += html.form("cleaning.py", base + html.hidden("action", "assign")
                             + html.select("maid_id", maids, t["employee_id"]), submit="Назначить", cls="form-inline op")
        return out

    body = html.table(
        ["№", "Номер", "Этаж", "Вид", "Статус", "Состояние номера", "Исполнитель", "Поставлено", "Действия"],
        [[t["task_id"], t["room_number"], t["floor"], esc(labels.CLEANING_TYPE[t["type"]]), html.badge("task", t["status"]),
          html.badge("room", t["room_status"]), esc(t["maid_name"]) or "—", html.dt(t["created_at"]), actions(t)]
         for t in tasks], empty="Заданий нет", cls="data cards")
    return ctx.page("Задания на уборку", body)


run(handler, roles=("receptionist", "maid", "manager", "sysadmin"))
