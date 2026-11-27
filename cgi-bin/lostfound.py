#!/usr/bin/env python3
"""Бюро находок: регистрация забытых вещей (горничные, служба приёма), выдача гостю, утилизация."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, html, labels
from app.cgi_io import redirect
from app.html import esc
from app.validate import Validator
from app.web import NotFound, run

ROLES = ("receptionist", "maid", "manager", "sysadmin")


def handler(ctx):
    req, conn = ctx.req, ctx.conn
    if req.method == "POST":
        v = Validator(req)
        action = v.choice("action", "Действие", {"add", "return", "dispose"})
        if action == "add":
            num = v.integer("room_number", "Номер комнаты", required=False, min_value=101, max_value=912)
            desc = v.string("description", "Описание", max_len=300, min_len=3)
            place = v.string("storage_place", "Место хранения", max_len=60)
            v.done()
            room = None
            if num:
                r = db.one(conn, "SELECT room_id FROM room WHERE room_number = %s", (num,))
                if r is None:
                    raise NotFound("Номер не найден")
                room = r["room_id"]
            with db.atomic(conn):
                conn.execute("""INSERT INTO lost_found_item (room_id, description, found_by, storage_place)
                                VALUES (%s, %s, %s, %s)""", (room, desc, ctx.user["employee_id"], place))
            msg = "Находка зарегистрирована"
        else:
            if ctx.user["role"] == "maid":
                raise NotFound("Выдача и утилизация выполняются службой приёма")
            item = v.integer("item_id", "Находка", min_value=1, max_value=10**9)
            guest = v.integer("guest_id", "Гость", required=(action == "return"), min_value=1, max_value=10**9)
            v.done()
            with db.atomic(conn):
                cur = conn.execute("""UPDATE lost_found_item SET status = %s, guest_id = %s, closed_at = now()
                                       WHERE item_id = %s AND status = 'stored'""",
                                   ("returned" if action == "return" else "disposed", guest, item))
                if cur.rowcount == 0:
                    raise db.UserError("Находка не найдена или уже выдана")
            msg = "Вещь выдана гостю" if action == "return" else "Вещь списана"
        return redirect(html.url("lostfound.py", msg=msg))

    status = req.get("status") or "stored"
    if status not in labels.LF_STATUS:
        status = "stored"
    rows = db.rows(conn, """SELECT l.*, r.room_number, e.full_name AS finder,
                                   g.last_name || ' ' || g.first_name AS guest_name
                              FROM lost_found_item l LEFT JOIN room r USING (room_id)
                              LEFT JOIN employee e ON e.employee_id = l.found_by
                              LEFT JOIN guest g ON g.guest_id = l.guest_id
                             WHERE l.status = %s::lf_status ORDER BY l.found_at DESC""", (status,))
    guests = {}
    if status == "stored" and ctx.user["role"] != "maid":
        guests = {str(g["guest_id"]): f'{g["name"]} (номер {g["room_number"]})' for g in db.rows(conn, """
            SELECT DISTINCT g.guest_id, g.last_name || ' ' || g.first_name AS name, r.room_number
              FROM booking b JOIN guest g USING (guest_id) JOIN room r USING (room_id)
             WHERE b.check_out >= current_date - 30 AND b.status IN ('checked_in', 'completed') ORDER BY name""")}

    def actions(i):
        if i["status"] != "stored" or ctx.user["role"] == "maid":
            return esc(i["guest_name"]) if i["guest_name"] else "—"
        base = html.hidden("item_id", i["item_id"])
        return (html.form("lostfound.py", base + html.hidden("action", "return")
                          + html.select("guest_id", guests, empty="— гость —"), submit="Выдать", cls="inline-form")
                + html.form("lostfound.py", base + html.hidden("action", "dispose"), submit="Списать",
                            cls="inline-form", confirm="Списать (утилизировать) вещь?"))

    body = ('<nav class="tabs">' + "".join(
        f'<a class="tab{" active" if k == status else ""}" href="lostfound.py?status={k}">{esc(t)}</a>'
        for k, t in labels.LF_STATUS.items()) + "</nav>")
    body += '<div class="panel"><h3>Зарегистрировать находку</h3>' + html.form("lostfound.py", (
        html.hidden("action", "add")
        + html.field("Номер комнаты", html.input_("room_number", "", "number", min=101, max=912), "room_number")
        + html.field("Описание вещи", html.input_("description", "", required=True, maxlength=300, size=40), "description")
        + html.field("Место хранения", html.select("storage_place", {p: p for p in (
            "Сейф службы приёма", "Камера хранения", "Хозяйственная служба")}), "storage_place")
    ), submit="Зарегистрировать") + "</div>"
    body += html.table(["Найдено", "Номер", "Вещь", "Нашёл", "Хранение", "Выдача / гость"],
                       [[html.dt(i["found_at"]), i["room_number"] or "—", esc(i["description"]), esc(i["finder"]),
                         esc(i["storage_place"]), actions(i)] for i in rows], empty="Записей нет")
    return ctx.page("Бюро находок", body)


run(handler, roles=ROLES)
