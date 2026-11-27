"""Снимки экрана для отчёта: Edge/Chrome в headless-режиме через Chrome DevTools Protocol.

    python docs/make_screenshots.py        -> docs/img/*.png
Перед запуском: БД развёрнута (db/deploy.py), браузер Microsoft Edge установлен.
"""
import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import websockets  # noqa: E402

from server.run_server import Handler  # noqa: E402

OUT = ROOT / "docs" / "img"
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
CDP_PORT = 9333


def login(base, user, password):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    data = urllib.parse.urlencode({"login": user, "password": password}).encode()
    try:
        opener.open(base + "/cgi-bin/login.py", data)
    except urllib.error.HTTPError as e:
        cookie = e.headers["Set-Cookie"]
        return cookie.split(";")[0].split("=", 1)[1]
    raise RuntimeError("login failed")


class Page:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def cmd(self, method, **params):
        self.n += 1
        my = self.n
        await self.ws.send(json.dumps({"id": my, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == my:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

    async def shot(self, url, name, width=1360, max_h=2200, js=None):
        await self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=800, deviceScaleFactor=1,
                       mobile=width < 500)
        await self.cmd("Page.navigate", url=url)
        await asyncio.sleep(4.0 if "cgi-bin" not in url else 1.8)
        if js:
            await self.cmd("Runtime.evaluate", expression=js, awaitPromise=True)
            await asyncio.sleep(2.0)
        m = await self.cmd("Page.getLayoutMetrics")
        h = min(int(m["cssContentSize"]["height"]), max_h)
        await self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=h, deviceScaleFactor=1, mobile=False)
        await asyncio.sleep(0.3)
        r = await self.cmd("Page.captureScreenshot", format="png")
        (OUT / f"{name}.png").write_bytes(base64.b64decode(r["data"]))
        print("  ", name)

    async def set_session(self, base, token, cookie="HOTELSID"):
        await self.cmd("Network.clearBrowserCookies")
        if token:
            await self.cmd("Network.setCookie", name=cookie, value=token, url=base)


async def run(base, scenes, terminals):
    exe = next(b for b in BROWSERS if os.path.exists(b))
    prof = tempfile.mkdtemp()
    proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={CDP_PORT}", f"--user-data-dir={prof}",
                             "--no-first-run", "--disable-gpu", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP_PORT}/json/list"))
                ws_url = next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        async with websockets.connect(ws_url, max_size=50_000_000) as ws:
            page = Page(ws)
            await page.cmd("Page.enable")
            await page.cmd("Network.enable")
            for role, items in scenes:
                if isinstance(role, tuple):
                    await page.set_session(base, role[1], role[0])
                else:
                    await page.set_session(base, role)
                for item in items:
                    path, name, *opt = item
                    await page.shot(base + path, name, **(opt[0] if opt else {}))
            for path, name in terminals:
                await page.shot(Path(path).as_uri(), name, width=1100)
    finally:
        proc.terminate()
        time.sleep(1)
        shutil.rmtree(prof, ignore_errors=True)


def terminal_html(title, text):
    from html import escape
    return (f'<!DOCTYPE html><meta charset="utf-8"><body style="margin:0;background:#0c0c0c">'
            f'<div style="background:#2b2b2b;color:#ddd;font:13px Segoe UI;padding:6px 10px">{escape(title)}</div>'
            f'<pre style="margin:0;padding:10px;color:#ccc;font:13px Consolas,monospace;white-space:pre-wrap">'
            f'{escape(text)}</pre></body>')


def psql_session(commands):
    """Выполнить команды psql и вернуть текст «как в консоли»."""
    psql = r"C:\Program Files\PostgreSQL\17\bin\psql.exe"
    out = []
    env = dict(os.environ, PGCLIENTENCODING="UTF8", PGPASSWORD="")
    for user, sql in commands:
        out.append(f"hotel=> -- подключение: psql -h 127.0.0.1 -U {user} -d hotel\nhotel=> {sql}")
        r = subprocess.run([psql, "-h", "127.0.0.1", "-w", "-U", user, "-d", "hotel", "-c", sql],
                           capture_output=True, env=env)
        text = (r.stdout + r.stderr).decode("utf-8", "replace")
        out.append("\n".join(l for l in text.splitlines() if "�" not in l and not l.startswith(("КОНТЕКСТ", "SQL-функция"))))
    return "\n".join(out)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    t = date.today()

    rec = login(base, "reception", "Reception2026")
    mgr = login(base, "manager", "Manager2026")
    maid = login(base, "maid1", "Maid2026")
    adm = login(base, "admin", "Admin2026")
    import psycopg
    with psycopg.connect(host="127.0.0.1", user="hotel_dba", dbname="hotel") as c:
        arrival = c.execute("SELECT booking_id FROM hotel.booking WHERE check_in = current_date "
                            "AND status = 'confirmed' LIMIT 1").fetchone()[0]
        inhouse = c.execute("SELECT b.booking_id FROM hotel.booking b JOIN hotel.room r USING (room_id) "
                            "WHERE r.room_number = 901 AND b.status = 'checked_in'").fetchone()[0]
        free_room = c.execute("SELECT room_id FROM hotel.fn_find_free_rooms(%s, %s, 2::smallint, 2::smallint) "
                              "LIMIT 1", (t + timedelta(7), t + timedelta(10))).fetchone()[0]

    q = urllib.parse.urlencode
    # гость сайта: вход в личный кабинет
    data = urllib.parse.urlencode({"action": "login", "email": "guest@example.com", "password": "Guest2026"}).encode()
    resp = urllib.request.urlopen(base + "/cgi-bin/public_api.py", data)
    guest_tok = resp.headers["Set-Cookie"].split(";")[0].split("=", 1)[1]
    eng = login(base, "engineer", "Engineer2026")
    with psycopg.connect(host="127.0.0.1", user="hotel_dba", dbname="hotel", autocommit=True) as c:
        maid_id = c.execute("SELECT employee_id FROM hotel.employee WHERE login = 'maid1'").fetchone()[0]
        task = c.execute("SELECT task_id FROM hotel.cleaning_task WHERE status = 'new' AND employee_id = %s LIMIT 1",
                         (maid_id,)).fetchone()
        if task:
            c.execute("SELECT hotel.fn_cleaning_start(%s, %s)", (task[0], maid_id))
        last_completed = c.execute("SELECT public_code FROM hotel.booking WHERE guest_id = 1 AND status = 'completed' "
                                   "ORDER BY check_out DESC LIMIT 1").fetchone()[0]
    search_js = ("document.querySelector('#searchForm [name=promo]').value='WELCOME10';"
                 "document.querySelector('#searchForm button').click();"
                 "new Promise(r=>setTimeout(r,1500))")
    dialog_js = (search_js + ".then(()=>{document.querySelector('[data-book]').click();"
                 "return new Promise(r=>setTimeout(r,1500));}).then(()=>{"
                 "const f=document.getElementById('bookForm');f.last_name.value='Иванов';f.first_name.value='Пётр';"
                 "f.phone.value='12345';f.email.value='ivanov@';f.querySelector('[type=submit]').click();})")
    scenes = [
        (None, [("/", "30_site_home", {"max_h": 6500}),
                ("/", "31_site_results", {"js": search_js, "max_h": 2600}),
                ("/", "36_site_auth_required", {"js": search_js + ".then(()=>document.querySelector('[data-book]').click())"
                                                         ".then(()=>new Promise(r=>setTimeout(r,1500)))", "max_h": 1000}),
                ("/", "35_site_mobile", {"width": 390, "max_h": 2400}),
                ("/account.html", "37_site_account_login", {"max_h": 1000})]),
        (("GUESTSID", guest_tok), [("/account.html", "33_site_account", {"max_h": 2400}),
                                   ("/account.html?code=" + last_completed, "34_site_find_booking", {"max_h": 2400}),
                                   ("/", "32_site_booking_dialog", {"js": dialog_js, "max_h": 1100})]),
        (eng, [("/cgi-bin/maintenance.py", "40_maintenance_engineer"), ("/cgi-bin/notifications.py", "50_notifications")]),
        (None, [("/cgi-bin/login.py", "01_login")]),
        (rec, [
            ("/cgi-bin/index.py", "02_board"),
            ("/cgi-bin/search.py?" + q({"check_in": t + timedelta(7), "check_out": t + timedelta(10), "guests": 2,
                                        "category": 2}), "03_search"),
            ("/cgi-bin/search.py?" + q({"check_in": t + timedelta(3), "check_out": t + timedelta(1), "guests": 9}),
             "04_search_errors"),
            ("/cgi-bin/booking_new.py?" + q({"room_id": free_room, "check_in": t + timedelta(7),
                                            "check_out": t + timedelta(10), "guests": 2, "q": "Сок"}), "05_booking_new"),
            (f"/cgi-bin/booking.py?id={arrival}", "06_booking_arrival"),
            (f"/cgi-bin/booking.py?id={inhouse}", "07_booking_inhouse", {"max_h": 2600}),
            ("/cgi-bin/cash.py", "41_cash"),
            ("/cgi-bin/bookings.py", "08_bookings"),
            ("/cgi-bin/guests.py", "09_guests"),
            ("/cgi-bin/api.py?" + q({"action": "free_rooms", "check_in": t + timedelta(1),
                                     "check_out": t + timedelta(2), "guests": 4, "category": 4}), "10_api_json"),
            ("/cgi-bin/reports.py", "11_forbidden"),
        ]),
        (maid, [("/cgi-bin/cleaning.py", "12_cleaning_maid"), ("/cgi-bin/lostfound.py", "42_lostfound"),
                ("/cgi-bin/inventory.py", "43_inventory")]),
        (mgr, [("/cgi-bin/reports.py", "13_reports"), ("/cgi-bin/cleaning.py", "14_cleaning_manager"),
               ("/cgi-bin/pricing.py?tab=promo", "45_pricing_promo"), ("/cgi-bin/pricing.py?tab=tariffs", "45b_pricing_tariffs"),
               ("/cgi-bin/content.py?tab=reviews", "46_content_reviews"), ("/cgi-bin/staff.py?tab=schedule", "47_staff_schedule"),
               ("/cgi-bin/staff.py", "47b_staff_employees")]),
        (adm, [("/cgi-bin/server.py?demo=1&q=%D0%B3%D0%BE%D1%81%D1%82%D1%8C", "15_server_env"),
               ("/cgi-bin/admin.py?tab=audit", "48_admin_audit"), ("/cgi-bin/admin.py?tab=db", "49_admin_db", {"max_h": 2600}),
               ("/cgi-bin/admin.py?tab=logins", "48b_admin_logins")]),
    ]

    tmp = Path(tempfile.mkdtemp())
    terms = {
        "20_psql_roles": ("psql — роли и права", [
            ("hotel_dba", "SELECT r.rolname, r.rolcanlogin AS login, r.rolconnlimit AS conn_limit, "
                          "string_agg(g.rolname, ', ') AS member_of FROM pg_roles r "
                          "LEFT JOIN pg_auth_members m ON m.member = r.oid LEFT JOIN pg_roles g ON g.oid = m.roleid "
                          "WHERE r.rolname LIKE 'hotel%' GROUP BY 1,2,3 ORDER BY 1;"),
            ("hotel_web", "UPDATE booking SET status = 'completed' WHERE booking_id = 1;"),
            ("hotel_web", "SELECT password_hash FROM employee LIMIT 1;"),
            ("hotel_analyst", "SELECT last_name, phone FROM guest LIMIT 1;"),
            ("hotel_analyst", "SELECT category_name, nights_sold, occupancy_pct, revenue_accommodation "
                              "FROM fn_report_occupancy(current_date - 30, current_date);"),
        ]),
        "21_psql_rules": ("psql — проверка бизнес-правил хранимыми функциями", [
            ("hotel_web", "SELECT fn_booking_create(2, (SELECT room_id FROM room WHERE room_number = 815), "
                          "current_date + 6, current_date + 7, 1::smallint, 'phone', NULL, 1);"),
            ("hotel_web", "SELECT fn_booking_create(2, (SELECT room_id FROM room WHERE room_number = 101), "
                          "current_date + 40, current_date + 41, 4::smallint, 'phone', NULL, 1);"),
            ("hotel_web", f"SELECT fn_check_out({inhouse}, 1);"),
            ("hotel_web", "SELECT fn_check_in((SELECT booking_id FROM booking WHERE status = 'created' LIMIT 1), 1);"),
            ("hotel_dba", "UPDATE booking SET status = 'created' WHERE status = 'completed';"),
            ("hotel_dba", "DELETE FROM payment WHERE payment_id = 1;"),
        ]),
        "22_psql_audit": ("psql — журнал аудита и регламентная процедура", [
            ("hotel_web", "CALL sp_housekeeping();"),
            ("hotel_dba", "SELECT audit_id, table_name, record_id, action, db_user, app_user, "
                          "new_data->>'status' AS new_status, changed_at::timestamp(0) "
                          "FROM audit_log WHERE table_name = 'booking' ORDER BY audit_id DESC LIMIT 8;"),
        ]),
        "23_psql_tables": ("psql — объекты схемы hotel", [
            ("hotel_dba", "SELECT c.relname AS object, CASE c.relkind WHEN 'r' THEN 'таблица' WHEN 'v' THEN "
                          "'представление' END AS kind, obj_description(c.oid) AS comment, "
                          "(SELECT count(*) FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attnum > 0 "
                          "AND NOT a.attisdropped) AS cols FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                          "WHERE n.nspname = 'hotel' AND c.relkind IN ('r','v') ORDER BY c.relkind, c.relname;"),
        ]),
    }
    terminals = []
    for name, (title, cmds) in terms.items():
        f = tmp / f"{name}.html"
        f.write_text(terminal_html(title, psql_session(cmds)), encoding="utf-8")
        terminals.append((str(f), name))

    asyncio.run(run(base, scenes, terminals))
    httpd.shutdown()


if __name__ == "__main__":
    main()
