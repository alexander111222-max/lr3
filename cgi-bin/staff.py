#!/usr/bin/env python3
"""Персонал и смены: сотрудники (учётные записи — администратор системы), график смен,
отделы и должности."""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import crud, db, html, labels
from app.cgi_io import redirect
from app.crud import Crud, Field
from app.html import MGMT, esc
from app.validate import Validator
from app.web import run


def employees(conn):
    return {e["employee_id"]: e["full_name"] for e in db.rows(conn, "SELECT employee_id, full_name FROM employee "
                                                                    "WHERE is_active ORDER BY full_name")}


def departments(conn):
    return {d["department_id"]: d["name"] for d in db.rows(conn, "SELECT * FROM department ORDER BY name")}


SHIFTS = Crud("shifts", "Смены", "work_shift", "shift_id", [
    Field("employee_id", "Сотрудник", "choice", options=employees), Field("shift_date", "Дата", "date"),
    Field("starts_at", "Начало", "time"), Field("ends_at", "Окончание", "time"),
    Field("note", "Примечание", required=False, max_len=100),
], order="shift_date DESC, employee_id", where="shift_date >= current_date - 7", can_delete=True, limit=400)
DEPTS = Crud("depts", "Отделы", "department", "department_id", [Field("name", "Отдел", max_len=60)], order="name")
POSITIONS = Crud("positions", "Должности", "job_position", "position_id", [
    Field("department_id", "Отдел", "choice", options=departments), Field("name", "Должность", max_len=60),
], order="department_id, name")
TABS = [("employees", "Сотрудники"), ("schedule", "График на неделю"), ("shifts", "Смены"),
        ("depts", "Отделы"), ("positions", "Должности")]


def employee_form(ctx, e):
    conn = ctx.conn
    pos = {str(p["position_id"]): f'{p["name"]} ({p["dept"]})' for p in db.rows(conn, """
        SELECT p.position_id, p.name, d.name AS dept FROM job_position p JOIN department d USING (department_id) ORDER BY 3, 2""")}
    e = e or {}
    floors = ",".join(map(str, e.get("floors") or []))
    inner = (html.hidden("tab", "employees") + (html.hidden("id", e["employee_id"]) if e else "")
             + html.field("ФИО", html.input_("full_name", e.get("full_name"), required=True, maxlength=150, size=30), "full_name")
             + html.field("Роль в системе", html.select("role", labels.ROLE, e.get("role")), "role")
             + html.field("Должность", html.select("position_id", pos, e.get("position_id"), empty="—"), "position_id")
             + html.field("Логин", html.input_("login", e.get("login"), required=True, maxlength=40), "login")
             + html.field("Пароль" + (" (оставьте пустым, чтобы не менять)" if e else ""),
                          html.input_("password", "", "password", required=not e, autocomplete="new-password"), "password")
             + html.field("Этажи горничной", html.input_("floors", floors, placeholder="1,2,3"), "floors")
             + html.field("Телефон", html.input_("phone", e.get("phone"), "tel"), "phone")
             + html.field("Активен", f'<input type="checkbox" name="is_active" value="1" id="f-is_active"'
                                    f'{" checked" if e.get("is_active", True) else ""}>', "is_active"))
    return (f'<div class="panel" id="form-employees"><h3>{"Изменение сотрудника" if e else "Новый сотрудник"}</h3>'
            + html.form("staff.py", inner, cls="form grid-form") + "</div>")


def handler(ctx):
    req, conn = ctx.req, ctx.conn
    tab = req.get("tab") or "employees"
    admin = ctx.user["role"] == "sysadmin"
    if req.method == "POST":
        if tab == "employees":
            ctx.require("sysadmin")
            v = Validator(req)
            eid = v.integer("id", "Сотрудник", required=False, min_value=1, max_value=10**9)
            name = v.person_name("full_name", "ФИО")
            role = v.choice("role", "Роль", labels.ROLE)
            pos = v.integer("position_id", "Должность", required=False, min_value=1, max_value=32000)
            login = v.string("login", "Логин", max_len=40, min_len=3, pattern=r"[a-z][a-z0-9_.]{2,39}",
                             pattern_msg="Логин: строчные латинские буквы, цифры, точка, подчёркивание")
            pwd = v.string("password", "Пароль", required=not eid, max_len=100, min_len=8)
            floors_raw = v.string("floors", "Этажи", required=False, max_len=30, pattern=r"[1-9](,[1-9])*",
                                  pattern_msg="Этажи через запятую, например 1,2,3")
            phone = v.phone("phone", required=False)
            active = req.get("is_active") == "1"
            floors = [int(x) for x in floors_raw.split(",")] if floors_raw else None
            v.check(role != "maid" or floors, "floors", "Для горничной укажите закреплённые этажи")
            v.done()
            db.call(conn, "SELECT fn_employee_save(%s, %s, %s, %s, %s, %s::smallint[], %s::smallint, %s, %s)",
                    (eid, name, role, login, pwd, floors, pos, phone, active))
            msg = "Сотрудник сохранён"
        else:
            msg = {"shifts": SHIFTS, "depts": DEPTS, "positions": POSITIONS}[tab].handle(ctx, "staff.py")
        return redirect(html.url("staff.py", tab=tab, msg=msg))

    body = crud.tabs("staff.py", TABS, tab)
    if tab == "employees":
        rows = db.rows(conn, """SELECT e.employee_id, e.full_name, e.role, e.login, e.is_active, e.floors, e.position_id,
                                       e.phone, e.hired_at, p.name AS position, d.name AS dept,
                                       (SELECT count(*) FROM cleaning_task t WHERE t.employee_id = e.employee_id
                                         AND t.status <> 'done') AS tasks
                                  FROM employee e LEFT JOIN job_position p USING (position_id)
                                  LEFT JOIN department d USING (department_id) ORDER BY e.is_active DESC, e.full_name""")
        body += html.table(["ФИО", "Должность", "Отдел", "Роль", "Логин", "Телефон", "Этажи", "Принят", "Статус", ""],
                           [[esc(e["full_name"]), esc(e["position"]), esc(e["dept"]), esc(labels.ROLE[e["role"]]),
                             esc(e["login"]), esc(e["phone"]), ",".join(map(str, e["floors"] or [])) or "—",
                             html.dt(e["hired_at"]), "активен" if e["is_active"] else "отключён",
                             html.link(html.url("staff.py", tab="employees", edit=e["employee_id"]) + "#form-employees",
                                       "Изменить") if admin else ""] for e in rows])
        if admin:
            cur = next((e for e in rows if str(e["employee_id"]) == req.get("edit")), None)
            body += employee_form(ctx, cur)
        else:
            body += html.alert("Учётные записи сотрудников изменяет администратор системы", "info")
    elif tab == "schedule":
        start = date.today() - timedelta(days=date.today().weekday())
        days = [start + timedelta(days=i) for i in range(7)]
        sh = db.rows(conn, """SELECT s.*, e.full_name, e.role FROM work_shift s JOIN employee e USING (employee_id)
                               WHERE s.shift_date BETWEEN %s AND %s""", (days[0], days[-1]))
        people = sorted({(s["full_name"], s["role"]) for s in sh})
        grid = {(s["full_name"], s["shift_date"]): f'{s["starts_at"]:%H:%M}–{s["ends_at"]:%H:%M}' for s in sh}
        body += html.table(["Сотрудник", "Роль"] + [("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")[d.weekday()] + d.strftime(" %d.%m") for d in days],
                           [[esc(n), esc(labels.ROLE[r])] + [grid.get((n, d), '<span class="muted">выходной</span>')
                                                             for d in days] for n, r in people])
    else:
        body += {"shifts": SHIFTS, "depts": DEPTS, "positions": POSITIONS}[tab].render(ctx, "staff.py")
    return ctx.page("Персонал и смены", body)


run(handler, roles=MGMT)
