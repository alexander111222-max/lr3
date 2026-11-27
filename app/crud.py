"""Типовой раздел «список + форма добавления/изменения» для справочников и контента.

Имена таблиц и столбцов берутся только из описания раздела (не из запроса пользователя)
и подставляются через psycopg.sql.Identifier; значения передаются параметрами.
Значения проверяются Validator по типу поля; ограничения CHECK/UNIQUE/FK дополнительно
контролирует СУБД (ошибки переводятся в сообщения db.translate).
"""
from datetime import date

from psycopg import sql

from . import db, html
from .validate import Validator


class Field:
    def __init__(self, name, label, kind="text", required=True, options=None, max_len=200, min_value=None,
                 max_value=None, pattern=None, show=True, edit=True):
        self.name, self.label, self.kind, self.required = name, label, kind, required
        self.options, self.max_len, self.min_value, self.max_value = options, max_len, min_value, max_value
        self.pattern, self.show, self.edit = pattern, show, edit

    def opts(self, conn):
        o = self.options
        return o(conn) if callable(o) else (o or {})

    def parse(self, v, conn):
        k, n, lb = self.kind, self.name, self.label
        if k == "bool":
            return v.req.get(n) in ("1", "on", "true")
        if k == "int":
            return v.integer(n, lb, self.required, self.min_value, self.max_value)
        if k == "dec":
            return v.decimal(n, lb, self.required, self.min_value, self.max_value)
        if k == "date":
            return v.date(n, lb, self.required, self.min_value, self.max_value)
        if k == "time":
            return v.string(n, lb, self.required, 5, 4, r"([01]\d|2[0-3]):[0-5]\d", "Время в формате ЧЧ:ММ")
        if k == "choice":
            val = v.choice(n, lb, {str(x) for x in self.opts(conn)}, self.required)
            return val
        return v.string(n, lb, self.required, self.max_len, 1, self.pattern)

    def control(self, value, conn):
        k, n = self.kind, self.name
        value = "" if value is None else value
        if k == "bool":
            chk = " checked" if value in (True, "on", "1") else ""
            return f'<input type="checkbox" name="{n}" id="f-{n}" value="1"{chk}>'
        if k == "choice":
            return html.select(n, self.opts(conn), value, empty=None if self.required else "—")
        if k == "textarea":
            return f'<textarea name="{n}" id="f-{n}" maxlength="{self.max_len}" rows="3">{html.esc(value)}</textarea>'
        t = {"int": "number", "dec": "number", "date": "date", "time": "time"}.get(k, "text")
        extra = {"step": "0.01"} if k == "dec" else {}
        if isinstance(value, str) is False and k == "time":
            value = value.strftime("%H:%M")
        return html.input_(n, value, t, required=self.required, maxlength=self.max_len if t == "text" else None,
                           min=self.min_value, max=self.max_value, **extra)

    def display(self, value, conn):
        if value is None:
            return "—"
        if self.kind == "bool":
            return "да" if value else "нет"
        if self.kind == "choice":
            return html.esc(self.opts(conn).get(value, self.opts(conn).get(str(value), value)))
        if self.kind == "date":
            return html.dt(value)
        if self.kind == "dec":
            return html.esc(f"{value:,.2f}".replace(",", " ").replace(".", ","))
        s = str(value)
        return html.esc(s if len(s) <= 120 else s[:117] + "…")


class Crud:
    def __init__(self, tab, title, table, key, fields, order="1", where=None, can_delete=False, limit=300):
        self.tab, self.title, self.table, self.key, self.fields = tab, title, table, key, fields
        self.order, self.where, self.can_delete, self.limit = order, where, can_delete, limit

    def rows(self, conn):
        q = sql.SQL("SELECT * FROM {} {} ORDER BY {} LIMIT {}").format(
            sql.Identifier(self.table), sql.SQL("WHERE " + self.where) if self.where else sql.SQL(""),
            sql.SQL(self.order), sql.Literal(self.limit))
        return db.rows(conn, q)

    def handle(self, ctx, script):
        """POST: сохранение (op=save) или удаление (op=delete). Возвращает текст сообщения."""
        v = Validator(ctx.req)
        rid = v.integer("id", "Запись", required=False, min_value=1, max_value=10**12)
        if ctx.req.get("op") == "delete" and self.can_delete:
            v.done()
            with db.atomic(ctx.conn):
                ctx.conn.execute(sql.SQL("DELETE FROM {} WHERE {} = %s").format(
                    sql.Identifier(self.table), sql.Identifier(self.key)), (rid,))
            return "Запись удалена"
        fields = [f for f in self.fields if f.edit]
        values = [f.parse(v, ctx.conn) for f in fields]
        v.done()
        cols = [sql.Identifier(f.name) for f in fields]
        with db.atomic(ctx.conn):
            if rid:
                q = sql.SQL("UPDATE {} SET ({}) = ROW({}) WHERE {} = %s").format(
                    sql.Identifier(self.table), sql.SQL(", ").join(cols),
                    sql.SQL(", ").join(sql.Placeholder() * len(cols)), sql.Identifier(self.key))
                cur = ctx.conn.execute(q, values + [rid])
                if cur.rowcount == 0:
                    raise db.UserError("Запись не найдена")
            else:
                q = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                    sql.Identifier(self.table), sql.SQL(", ").join(cols),
                    sql.SQL(", ").join(sql.Placeholder() * len(cols)))
                ctx.conn.execute(q, values)
        return "Изменения сохранены" if rid else "Запись добавлена"

    def render(self, ctx, script, editable=True, errors=None):
        conn = ctx.conn
        edit_id = ctx.req.get("edit")
        rows = self.rows(conn)
        shown = [f for f in self.fields if f.show]
        body_rows = []
        current = None
        for r in rows:
            cells = [f.display(r.get(f.name), conn) for f in shown]
            if editable:
                act = html.link(html.url(script, tab=self.tab, edit=r[self.key]) + "#form-" + self.tab, "Изменить", "btn-link")
                if self.can_delete:
                    act += html.form(script, html.hidden("tab", self.tab) + html.hidden("op", "delete")
                                     + html.hidden("id", r[self.key]), submit="Удалить", cls="inline-form",
                                     confirm="Удалить запись?")
                cells.append(act)
            body_rows.append(cells)
            if edit_id and str(r[self.key]) == edit_id:
                current = r
        out = html.table([f.label for f in shown] + (["" ] if editable else []), body_rows, cls="data compact")
        if editable:
            inner = html.hidden("tab", self.tab) + (html.hidden("id", current[self.key]) if current else "")
            for f in self.fields:
                if f.edit:
                    inner += html.field(f.label, f.control(current.get(f.name) if current else None, conn), f.name, errors)
            title = "Изменение записи" if current else "Новая запись"
            out += (f'<div class="panel" id="form-{self.tab}"><h3>{title}</h3>'
                    + html.form(script, inner, submit="Сохранить", cls="form grid-form")
                    + (html.link(html.url(script, tab=self.tab), "Отменить изменение") if current else "") + "</div>")
        return out


def tabs(script, items, active):
    return '<nav class="tabs">' + "".join(
        f'<a class="tab{" active" if k == active else ""}" href="{html.esc(html.url(script, tab=k))}">{html.esc(t)}</a>'
        for k, t in items) + "</nav>"


def today():
    return date.today()
