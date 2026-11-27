#!/usr/bin/env python3
"""Администрирование (администратор системы). Журналы читаются через отдельное подключение под
ролью hotel_dba: роли CGI-сервиса hotel_web доступ к журналу аудита и попыткам входа закрыт."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import crud, db, html, labels
from app.cgi_io import redirect
from app.html import esc
from app.validate import Validator
from app.web import run

TABS = [("audit", "Журнал аудита"), ("logins", "Попытки входа"), ("mail", "Очередь писем"),
        ("settings", "Настройки"), ("db", "Объекты БД")]


def handler(ctx):
    req = ctx.req
    tab = req.get("tab") or "audit"
    aconn = db.connect("admin", app_user=ctx.user["login"])
    try:
        if req.method == "POST":
            v = Validator(req)
            if tab == "settings":
                key = v.string("key", "Параметр", max_len=50, pattern=r"[a-z_]+")
                value = v.string("value", "Значение", max_len=500)
                v.done()
                db.call(aconn, "UPDATE app_setting SET value = %s WHERE key = %s", (value, key))
                msg = "Настройка сохранена"
            else:
                db.call(aconn, "UPDATE email_outbox SET status = 'sent', sent_at = now() WHERE status = 'queued'")
                msg = "Очередь писем обработана (демонстрационная отправка)"
            return redirect(html.url("admin.py", tab=tab, msg=msg))

        body = crud.tabs("admin.py", TABS, tab)
        if tab == "audit":
            table = req.get("table")
            rows = db.rows(aconn, """SELECT * FROM audit_log WHERE (%s = '' OR table_name = %s)
                                     ORDER BY audit_id DESC LIMIT 150""", (table, table))
            tabs = [r["table_name"] for r in db.rows(aconn, "SELECT DISTINCT table_name FROM audit_log ORDER BY 1")]
            body += html.form("admin.py", html.hidden("tab", "audit") + html.select("table", {t: t for t in tabs}, table,
                                                                                    empty="Все таблицы"),
                              method="get", submit="Показать", cls="form")

            def diff(r):
                if r["action"] != "U":
                    return esc(", ".join(f"{k}={v}" for k, v in list((r["new_data"] or r["old_data"]).items())[:4]))
                ch = [f"{k}: {r['old_data'].get(k)} → {v}" for k, v in r["new_data"].items() if r["old_data"].get(k) != v]
                return esc("; ".join(ch))
            body += html.table(["№", "Время", "Таблица", "Запись", "Операция", "Роль СУБД", "Сотрудник", "Изменения"],
                               [[r["audit_id"], html.dt(r["changed_at"]), esc(r["table_name"]), r["record_id"],
                                 {"I": "вставка", "U": "изменение", "D": "удаление"}[r["action"]], esc(r["db_user"]),
                                 esc(r["app_user"]) or "—", diff(r)] for r in rows])
        elif tab == "logins":
            stat = db.one(aconn, """SELECT count(*) FILTER (WHERE NOT success) AS bad, count(*) AS total
                                      FROM login_attempt WHERE attempted_at > now() - interval '24 hours'""")
            body += html.kpis([("Попыток за сутки", stat["total"]), ("Неудачных", stat["bad"])])
            rows = db.rows(aconn, "SELECT * FROM login_attempt ORDER BY attempted_at DESC LIMIT 150")
            body += html.table(["Время", "Логин", "Портал", "Результат", "IP-адрес"],
                               [[html.dt(r["attempted_at"]), esc(r["login"]), "сотрудники" if r["is_staff"] else "гости",
                                 '<span class="badge req-done">успех</span>' if r["success"]
                                 else '<span class="badge req-rejected">отказ</span>', esc(r["remote_addr"])] for r in rows])
        elif tab == "mail":
            rows = db.rows(aconn, "SELECT * FROM email_outbox ORDER BY email_id DESC LIMIT 100")
            body += html.form("admin.py", html.hidden("tab", "mail"), submit="Отправить письма из очереди", cls="form")
            body += html.table(["№", "Создано", "Получатель", "Тема", "Статус", "Отправлено"],
                               [[r["email_id"], html.dt(r["created_at"]), esc(r["recipient"]), esc(r["subject"]),
                                 html.badge("mail", r["status"]), html.dt(r["sent_at"])] for r in rows])
        elif tab == "settings":
            for s in db.rows(aconn, "SELECT * FROM app_setting ORDER BY key"):
                body += html.form("admin.py", html.hidden("tab", "settings") + html.hidden("key", s["key"])
                                  + html.field(f'{s["description"]} ({s["key"]})',
                                               html.input_("value", s["value"], required=True, maxlength=500, size=60)),
                                  submit="Сохранить", cls="form panel")
        else:
            rows = db.rows(aconn, """SELECT c.relname AS name, CASE c.relkind WHEN 'r' THEN 'таблица' ELSE 'представление' END AS kind,
                                            c.reltuples::bigint AS approx_rows, pg_size_pretty(pg_total_relation_size(c.oid)) AS size
                                       FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                                      WHERE n.nspname = 'hotel' AND c.relkind IN ('r', 'v') ORDER BY c.relkind, c.relname""")
            n_tab = sum(1 for r in rows if r["kind"] == "таблица")
            n_fn = db.one(aconn, "SELECT count(*) n FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                                 "WHERE nspname = 'hotel'")["n"]
            body += html.kpis([("Таблиц", n_tab), ("Представлений", len(rows) - n_tab), ("Функций и процедур", n_fn),
                               ("Размер БД", db.one(aconn, "SELECT pg_size_pretty(pg_database_size(current_database())) s")["s"])])
            body += html.table(["Объект", "Вид", "Строк (оценка)", "Размер"],
                               [[esc(r["name"]), r["kind"], max(r["approx_rows"], 0) if r["kind"] == "таблица" else "—",
                                 esc(r["size"])] for r in rows])
        return ctx.page("Администрирование", body)
    finally:
        aconn.close()


run(handler, roles=("sysadmin",))
