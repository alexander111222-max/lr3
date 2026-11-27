"""Сквозные (интеграционные) испытания: web-сервер + CGI-сервис + PostgreSQL.

    python db/deploy.py --drop          # чистая БД с демонстрационными данными
    python -m unittest tests.test_e2e -v
"""
import json
import os
import time
import re
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer

from server.run_server import Handler


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Client:
    def __init__(self, base):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()), NoRedirect)

    def req(self, path, data=None, params=None):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        try:
            r = self.opener.open(urllib.request.Request(url, data=body), timeout=60)
        except urllib.error.HTTPError as e:
            r = e
        return r.status if hasattr(r, "status") else r.code, dict(r.headers), r.read().decode("utf-8")

    def req_raw(self, path, body):
        try:
            r = self.opener.open(urllib.request.Request(self.base + path, data=body.encode()), timeout=60)
        except urllib.error.HTTPError as e:
            r = e
        return getattr(r, "status", None) or r.code, dict(r.headers), r.read().decode("utf-8")

    def json(self, path, data=None, **params):
        params["format"] = "json"
        code, _, body = self.req(path, data, params)
        return code, json.loads(body)

    def login(self, login, password):
        code, headers, _ = self.req("/cgi-bin/login.py", {"login": login, "password": password})
        assert code == 303, code
        return headers


class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def client(self, login=None, password=None):
        c = Client(self.base)
        if login:
            c.login(login, password)
        return c

    def test_01_static_and_auth(self):
        c = self.client()
        self.assertEqual(c.req("/")[0], 200)
        code, headers, _ = c.req("/cgi-bin/index.py")
        self.assertEqual(code, 303)
        self.assertIn("login.py", headers["Location"])
        code, _, body = c.req("/cgi-bin/login.py", {"login": "reception", "password": "wrong"})
        self.assertEqual(code, 401)
        self.assertIn("Неверный логин или пароль", body)
        code, _, body = c.req("/cgi-bin/login.py", {"login": "x';--", "password": "1"})
        self.assertIn("Логин", body)                                   # серверная проверка формата
        headers = c.login("reception", "Reception2026")
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        code, _, body = c.req("/cgi-bin/index.py")
        self.assertEqual(code, 200)
        self.assertIn("Номерной фонд", body)

    def test_02_search_validation(self):
        c = self.client("reception", "Reception2026")
        t = date.today()
        _, _, body = c.req("/cgi-bin/search.py", params={"check_in": t + timedelta(3), "check_out": t + timedelta(1),
                                                         "guests": 2})
        self.assertIn("позже даты заезда", body)
        _, _, body = c.req("/cgi-bin/search.py", params={"check_in": "2020-13-01", "check_out": "x", "guests": 9})
        self.assertIn("ГГГГ-ММ-ДД", body)
        code, data = c.json("/cgi-bin/search.py", check_in=t + timedelta(2), check_out=t + timedelta(4), guests=2)
        self.assertEqual(code, 200)
        self.assertTrue(data["rooms"])
        code, data = c.json("/cgi-bin/search.py", check_in=t, check_out=t + timedelta(1), guests=7)
        self.assertEqual(code, 422)

    def test_03_full_stay_cycle(self):
        c = self.client("reception", "Reception2026")
        t = date.today()
        _, data = c.json("/cgi-bin/api.py", action="free_rooms", check_in=t, check_out=t + timedelta(2), guests=1,
                         category=1)
        room = data["rooms"][0]
        params = {"room_id": room["room_id"], "check_in": t, "check_out": t + timedelta(2), "guests": 1}
        guest = {"last_name": "Тестов", "first_name": "Пётр", "birth_date": "1990-05-05", "doc_type": "passport_rf",
                 "doc_number": "4099 " + str(100000 + time.time_ns() // 1000 % 899999), "phone": "8 (911) 000-00-00",
                 "loyalty": "regular", "channel": "front_desk"}
        # некорректные данные — проверка на стороне CGI
        code, _, body = c.req("/cgi-bin/booking_new.py", {**params, **guest, "phone": "abc", "email": "bad@"})
        self.assertEqual(code, 200)
        self.assertIn("Телефон", body)
        self.assertIn("E-mail", body)
        # корректные — гость и бронь создаются
        code, headers, _ = c.req("/cgi-bin/booking_new.py", {**params, **guest})
        self.assertEqual(code, 303, headers)
        bid = int(re.search(r"id=(\d+)", headers["Location"]).group(1))
        # БП-1: повторная бронь того же номера на те же даты
        _, data = c.json("/cgi-bin/api.py", action="free_rooms", check_in=t, check_out=t + timedelta(2), guests=1,
                         category=1)
        self.assertNotIn(room["room_id"], [r["room_id"] for r in data["rooms"]])
        code, _, body = c.req("/cgi-bin/booking_new.py", {**params, **guest, "doc_number": "4099 000001"})
        self.assertEqual(code, 409)
        self.assertIn("БП-1", body)

        _, b = c.json("/cgi-bin/booking.py", id=bid)
        self.assertEqual(b["booking"]["status"], "created")
        # заселение без оплаты запрещено (БП-5)
        code, _, body = c.req("/cgi-bin/booking.py", {"id": bid, "action": "checkin"})
        self.assertEqual(code, 409)
        self.assertIn("БП-5", body)
        # оплата первых суток -> «Подтверждена»
        first = b["booking"]["first_night_cost"]
        self.assertEqual(c.req("/cgi-bin/booking.py", {"id": bid, "action": "pay", "amount": first,
                                                       "method": "card"})[0], 303)
        self.assertEqual(c.json("/cgi-bin/booking.py", id=bid)[1]["booking"]["status"], "confirmed")
        # переплата отклоняется
        code, _, body = c.req("/cgi-bin/booking.py", {"id": bid, "action": "pay", "amount": "99999999", "method": "card"})
        self.assertIn(code, (409, 422))
        # заселение, услуга
        self.assertEqual(c.req("/cgi-bin/booking.py", {"id": bid, "action": "checkin"})[0], 303)
        self.assertEqual(c.req("/cgi-bin/booking.py", {"id": bid, "action": "service", "service_id": 2,
                                                       "quantity": 2})[0], 303)
        # выселение с задолженностью запрещено (БП-10) — при досрочном выезде долг = услуга (+ ранний заезд)
        bal = c.json("/cgi-bin/booking.py", id=bid)[1]["booking"]["balance"]
        code, _, body = c.req("/cgi-bin/booking.py", {"id": bid, "action": "checkout"})
        self.assertEqual(code, 409)
        self.assertIn("БП-10", body)
        _, b = c.json("/cgi-bin/booking.py", id=bid)
        self.assertEqual(b["booking"]["balance"], bal)                 # откат транзакции целиком
        # гасим долг с учётом сторнирования неиспользованных суток и выселяем
        _, b = c.json("/cgi-bin/booking.py", id=bid)
        unused = sum(float(i["amount"]) for i in b["items"]
                     if i["kind"] == "accommodation" and i["stay_date"] >= str(t + timedelta(1)) and not i["is_void"])
        debt = round(float(b["booking"]["balance"]) - unused, 2)
        if debt > 0:
            self.assertEqual(c.req("/cgi-bin/booking.py", {"id": bid, "action": "pay", "amount": debt,
                                                           "method": "cash"})[0], 303)
        code, headers, _ = c.req("/cgi-bin/booking.py", {"id": bid, "action": "checkout"})
        self.assertEqual(code, 303, headers)
        _, b = c.json("/cgi-bin/booking.py", id=bid)
        self.assertEqual(b["booking"]["status"], "completed")
        if float(b["booking"]["balance"]) < 0:
            self.assertEqual(c.req("/cgi-bin/booking.py", {"id": bid, "action": "refund", "method": "cash"})[0], 303)
        rooms = c.json("/cgi-bin/api.py", action="rooms")[1]["rooms"]
        self.assertEqual(next(r for r in rooms if r["room_id"] == room["room_id"])["status"], "dirty")

        # горничная этажа выполняет выездную уборку -> номер свободен
        floor = room["floor"]
        maid = self.client(f"maid{(floor - 1) // 3 + 1}", "Maid2026")
        tasks = maid.json("/cgi-bin/cleaning.py")[1]["tasks"]
        task = next(x for x in tasks if x["room_id"] == room["room_id"] and x["status"] == "new")
        self.assertEqual(maid.req("/cgi-bin/cleaning.py", {"task_id": task["task_id"], "action": "start"})[0], 303)
        # без чек-листа завершить нельзя
        self.assertEqual(maid.req("/cgi-bin/cleaning.py", {"task_id": task["task_id"], "action": "finish"})[0], 409)
        page = maid.req("/cgi-bin/cleaning.py")[2]
        items = sorted(set(re.findall(r'name="item" value="(\d+)"', page)))
        self.assertTrue(items)
        body = urllib.parse.urlencode([("task_id", task["task_id"]), ("action", "finish")] + [("item", i) for i in items])
        code, _, _ = maid.req_raw("/cgi-bin/cleaning.py", body)
        self.assertEqual(code, 303)
        rooms = c.json("/cgi-bin/api.py", action="rooms")[1]["rooms"]
        self.assertEqual(next(r for r in rooms if r["room_id"] == room["room_id"])["status"], "free")

    def test_04_cancel_rules(self):
        c = self.client("reception", "Reception2026")
        t = date.today()
        _, data = c.json("/cgi-bin/api.py", action="free_rooms", check_in=t + timedelta(5),
                         check_out=t + timedelta(6), guests=1)
        room = data["rooms"][-1]
        code, headers, _ = c.req("/cgi-bin/booking_new.py", {
            "room_id": room["room_id"], "check_in": t + timedelta(5), "check_out": t + timedelta(6), "guests": 1,
            "guest_id": 2, "channel": "phone"})
        bid = int(re.search(r"id=(\d+)", headers["Location"]).group(1))
        code, _, _ = c.req("/cgi-bin/booking.py", {"id": bid, "action": "cancel"})
        self.assertEqual(code, 303)
        _, b = c.json("/cgi-bin/booking.py", id=bid)
        self.assertEqual(b["booking"]["status"], "cancelled")
        self.assertEqual(float(b["booking"]["total"]), 0.0)          # отмена за >24 ч — без удержания (БП-7)

    def test_05_roles(self):
        maid = self.client("maid1", "Maid2026")
        self.assertEqual(maid.req("/cgi-bin/reports.py")[0], 403)
        self.assertEqual(maid.req("/cgi-bin/booking_new.py")[0], 403)
        rec = self.client("reception", "Reception2026")
        self.assertEqual(rec.req("/cgi-bin/server.py")[0], 403)
        mgr = self.client("manager", "Manager2026")
        code, _, body = mgr.req("/cgi-bin/reports.py")
        self.assertEqual(code, 200)
        self.assertIn("hotel_analyst", body)                          # отчёт читается под ролью аналитика
        code, headers, body = mgr.req("/cgi-bin/reports.py", params={"format": "csv"})
        self.assertIn("text/csv", headers["Content-Type"])
        code, headers, body = mgr.req("/cgi-bin/chart.py")
        self.assertIn("image/svg+xml", headers["Content-Type"])
        self.assertTrue(body.startswith("<svg"))
        adm = self.client("admin", "Admin2026")
        code, _, body = adm.req("/cgi-bin/server.py", params={"x": "<script>"})
        self.assertEqual(code, 200)
        self.assertIn("CGI/1.1", body)
        self.assertNotIn("<script>", body.split("<main")[1])          # экранирование вывода


    # ------------------------------------------------------------------
    def test_06_public_site(self):
        c = Client(self.base)
        api = "/cgi-bin/public_api.py"

        def call(action, data=None, **params):
            if data is not None:
                code, _, body = c.req(api, {"action": action, **data})
            else:
                code, _, body = c.req(api, params={"action": action, **params})
            return code, json.loads(body)

        self.assertEqual(c.req("/")[0], 200)
        self.assertIn("searchForm", c.req("/index.html")[2])
        self.assertIn("findForm", c.req("/account.html")[2])
        code, d = call("catalog")
        self.assertEqual(len(d["categories"]), 4)
        self.assertTrue(d["categories"][0]["photos"])
        t = date.today()
        ci, co = t + timedelta(4), t + timedelta(6)
        code, d = call("search", check_in=ci, check_out=co, guests=2, promo="WELCOME10")
        self.assertEqual(code, 200)
        self.assertEqual(float(d["results"][0]["promo_pct"]), 10.0)
        code, d = call("search", check_in=ci, check_out=co, guests=2, promo="NOSUCH")
        self.assertEqual(code, 409)
        base = {"check_in": ci, "check_out": co, "guests": 2, "category_id": 2, "promo": "WELCOME10",
                "last_name": "Сайтов", "first_name": "Олег", "birth_date": "1991-02-03", "doc_type": "passport_rf",
                "doc_number": "4012" + str(200000 + time.time_ns() // 1000 % 799999), "phone": "+79007770011",
                "email": "site@example.com", "agree": "1"}
        code, d = call("book", {**base, "phone": "123", "agree": ""})
        self.assertEqual(code, 422)
        self.assertIn("phone", d["fields"])
        self.assertIn("agree", d["fields"])
        code, d = call("book", base)
        self.assertEqual(code, 201, d)
        pc = d["booking"]["public_code"]
        self.assertEqual(call("booking", code=pc, contact="wrong@example.com")[0], 409)
        code, d = call("booking", code=pc, contact="+7 900 777-00-11")
        self.assertEqual(d["booking"]["status"], "created")
        code, d = call("pay", {"code": pc, "contact": "site@example.com"})
        self.assertEqual(code, 200, d)
        code, d = call("booking", code=pc, contact="site@example.com")
        self.assertEqual(d["booking"]["status"], "confirmed")
        self.assertEqual(float(d["booking"]["balance"]), 0.0)
        self.assertEqual(call("cancel", {"code": pc, "contact": "site@example.com"})[0], 200)
        # учётная запись гостя
        self.assertEqual(call("login", {"email": "guest@example.com", "password": "bad"})[0], 409)
        self.assertEqual(call("login", {"email": "guest@example.com", "password": "Guest2026"})[0], 200)
        code, d = call("me")
        self.assertEqual(d["account"]["email"], "guest@example.com")
        code, d = call("my_bookings")
        done = [b for b in d["bookings"] if b["status"] == "completed"]
        self.assertTrue(done)
        results = [call("review", {"code": b["public_code"], "rating": 5, "title": "Отлично",
                                   "body": "Всё понравилось, спасибо персоналу!"})[0] for b in done]
        # при повторном прогоне отзывы уже оставлены — тогда отказ должен быть именно по этой причине
        if 200 not in results:
            msg = call("review", {"code": done[0]["public_code"], "rating": 5, "title": "Отлично",
                                  "body": "Всё понравилось, спасибо персоналу!"})[1]["error"]
            self.assertIn("уже оставлен", msg)
        self.assertEqual(call("contact", {"name": "Тест", "email": "t@example.com", "subject": "Вопрос",
                                          "body": "Есть ли парковка для автобуса?"})[0], 200)
        self.assertEqual(call("subscribe", {"email": "news@example.com"})[0], 200)
        self.assertEqual(call("logout", {})[0], 200)
        self.assertIsNone(call("me")[1]["account"])
        # роль hotel_public не имеет прямого доступа к таблицам
        import psycopg
        with psycopg.connect(host="127.0.0.1", user="hotel_public", dbname="hotel") as pg:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                pg.execute("SELECT * FROM hotel.guest LIMIT 1")

    def test_07_staff_modules(self):
        today = date.today()
        maid = self.client("maid1", "Maid2026")
        code, h, _ = maid.req("/cgi-bin/maintenance.py", {"action": "create", "room_number": 101,
                                                          "description": "Перегорела лампа в санузле", "priority": "high"})
        self.assertEqual(code, 303)
        rid = int(re.search(r"№(\d+)", urllib.parse.unquote(h["Location"])).group(1))
        self.assertEqual(maid.req("/cgi-bin/maintenance.py", {"request_id": rid, "status": "done"})[0], 403)
        eng = self.client("engineer", "Engineer2026")
        self.assertIn("Перегорела лампа", eng.req("/cgi-bin/maintenance.py")[2])
        self.assertEqual(eng.req("/cgi-bin/maintenance.py", {"request_id": rid, "status": "done"})[0], 409)
        self.assertEqual(eng.req("/cgi-bin/maintenance.py", {"request_id": rid, "status": "done",
                                                             "resolution": "Лампа заменена"})[0], 303)
        self.assertEqual(eng.req("/cgi-bin/notifications.py")[0], 200)
        self.assertEqual(eng.req("/cgi-bin/index.py")[0], 403)
        self.assertEqual(maid.req("/cgi-bin/lostfound.py", {"action": "add", "room_number": 102,
                                                            "description": "Очки в футляре",
                                                            "storage_place": "Камера хранения"})[0], 303)
        self.assertEqual(maid.req("/cgi-bin/inventory.py", {"item_id": 1, "kind": "out", "qty": 5,
                                                            "reason": "Выдача на 1 этаж"})[0], 303)
        self.assertEqual(maid.req("/cgi-bin/inventory.py", {"item_id": 1, "kind": "in", "qty": 5,
                                                            "reason": "Поставка"})[0], 403)
        rec = self.client("reception", "Reception2026")
        self.assertEqual(rec.req("/cgi-bin/cash.py", {"action": "close", "amount": 10000})[0], 303)
        self.assertEqual(rec.req("/cgi-bin/cash.py", {"action": "open", "amount": 5000})[0], 303)
        self.assertEqual(rec.req("/cgi-bin/cash.py", {"action": "open", "amount": 5000})[0], 409)
        self.assertEqual(rec.req("/cgi-bin/pricing.py")[0], 403)
        mgr = self.client("manager", "Manager2026")
        for page in ("pricing.py?tab=tariffs", "pricing.py?tab=promo", "pricing.py?tab=quotas", "pricing.py?tab=seasons",
                     "content.py", "content.py?tab=messages", "content.py?tab=faq", "staff.py",
                     "staff.py?tab=schedule", "staff.py?tab=shifts", "inventory.py?tab=items", "reports.py"):
            self.assertEqual(mgr.req("/cgi-bin/" + page)[0], 200, page)
        code = mgr.req("/cgi-bin/pricing.py", {"tab": "promo", "code": "TEST" + str(time.time_ns() // 1000 % 10**8),
                                               "discount_pct": 7, "valid_from": today, "valid_to": today + timedelta(30),
                                               "max_uses": 10, "is_active": "1"})[0]
        self.assertEqual(code, 303)
        code, _, body = mgr.req("/cgi-bin/pricing.py", {"tab": "promo", "code": "bad code", "discount_pct": 99,
                                                        "valid_from": "x", "valid_to": "", "max_uses": 0})
        self.assertEqual(code, 422)
        self.assertEqual(mgr.req("/cgi-bin/content.py", {"tab": "news", "title": "Тестовая новость",
                                                         "body": "Текст новости", "is_published": "1"})[0], 303)
        self.assertEqual(mgr.req("/cgi-bin/staff.py", {"tab": "employees", "full_name": "Тестов Тест", "role": "maid",
                                                       "login": "test.maid", "password": "Passw0rd1"})[0], 403)
        adm = self.client("admin", "Admin2026")
        for tab in ("audit", "logins", "mail", "settings", "db"):
            self.assertEqual(adm.req("/cgi-bin/admin.py", params={"tab": tab})[0], 200, tab)
        self.assertIn("Таблиц", adm.req("/cgi-bin/admin.py", params={"tab": "db"})[2])
        login = "tmaid" + str(time.time_ns() // 1000 % 10**8)
        self.assertEqual(adm.req("/cgi-bin/staff.py", {"tab": "employees", "full_name": "Тестова Анна", "role": "maid",
                                                       "login": login, "password": "Passw0rd1", "floors": "9",
                                                       "is_active": "1"})[0], 303)
        self.client(login, "Passw0rd1")
        self.assertEqual(adm.req("/cgi-bin/notifications.py", {})[0], 303)


if __name__ == "__main__":
    unittest.main()
