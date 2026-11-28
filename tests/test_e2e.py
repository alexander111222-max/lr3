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

from app.config import get_config
from server.run_server import Handler


def pg_connect(role_key):
    """Подключение к БД под прикладной ролью с паролем из config.ini."""
    import psycopg
    cfg = get_config()
    return psycopg.connect(host=cfg.get("database", "host"), port=cfg.get("database", "port"),
                           dbname=cfg.get("database", "dbname"), user=cfg.get("roles", role_key + "_user"),
                           password=cfg.get("roles", role_key + "_password"), autocommit=True)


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
        api = "/cgi-bin/public_api.py"

        def caller(c):
            def call(action, data=None, **params):
                if data is not None:
                    code, _, body = c.req(api, {"action": action, **data})
                else:
                    code, _, body = c.req(api, params={"action": action, **params})
                return code, json.loads(body)
            return call

        anon = Client(self.base)
        call = caller(anon)
        self.assertEqual(anon.req("/")[0], 200)
        self.assertIn("searchForm", anon.req("/index.html")[2])
        self.assertIn("loginForm", anon.req("/account.html")[2])
        code, d = call("catalog")
        self.assertEqual(len(d["categories"]), 4)
        self.assertTrue(d["categories"][0]["photos"])
        # подробная страница номера
        self.assertIn("photoGrid", anon.req("/room.html?id=4")[2])
        code, d = call("category", id=4)
        self.assertEqual(code, 200)
        self.assertEqual(len(d["category"]["photos"]), 5)
        self.assertTrue(d["category"]["long_description"])
        self.assertTrue({a["group"] for a in d["category"]["amenities"]})
        self.assertEqual(len(d["others"]), 3)
        self.assertEqual(sum(d["distribution"].values()), d["category"]["reviews_count"])
        self.assertEqual(call("category", id=999)[0], 409)
        self.assertEqual(call("category", id="x")[0], 422)
        t = date.today()
        ci, co = t + timedelta(4), t + timedelta(6)
        # поиск доступен без входа
        code, d = call("search", check_in=ci, check_out=co, guests=2, promo="WELCOME10")
        self.assertEqual(code, 200)
        self.assertEqual(float(d["results"][0]["promo_pct"]), 10.0)
        self.assertEqual(call("search", check_in=ci, check_out=co, guests=2, promo="NOSUCH")[0], 409)
        base = {"check_in": ci, "check_out": co, "guests": 2, "category_id": 2, "promo": "WELCOME10",
                "last_name": "Сайтов", "first_name": "Олег", "birth_date": "1991-02-03", "doc_type": "passport_rf",
                "doc_number": "4012" + str(200000 + time.time_ns() // 1000 % 799999), "phone": "+79007770011",
                "email": "site@example.com", "agree": "1"}
        # без входа: бронирование, оплата, просмотр брони запрещены (401)
        code, d = call("book", base)
        self.assertEqual(code, 401)
        self.assertTrue(d["auth_required"])
        for action in ("pay", "cancel"):
            self.assertEqual(call(action, {"code": "AAAAAAAA"})[0], 401)
        self.assertEqual(call("booking", code="AAAAAAAA")[0], 401)
        self.assertEqual(call("my_bookings")[0], 401)
        # регистрация нового гостя
        user = Client(self.base)
        ucall = caller(user)
        email = f"user{time.time_ns() % 10**9}@example.com"
        self.assertEqual(ucall("register", {"email": email, "password": "short", "full_name": "Сайтов Олег"})[0], 422)
        code, d = ucall("register", {"email": email, "password": "Passw0rd1", "full_name": "Сайтов Олег",
                                     "phone": "+79007770011"})
        self.assertEqual(code, 201, d)
        # профиль: телефон и имя меняются без пароля; e-mail и пароль — только с текущим паролем
        prof = {"full_name": "Сайтов Олег Петрович", "phone": "8 (900) 777-00-22", "email": email}
        self.assertEqual(ucall("profile", prof)[0], 200)
        self.assertEqual(ucall("me")[1]["account"]["phone"], "+79007770022")
        new_email = "new." + email
        code, d = ucall("profile", {**prof, "email": new_email})
        self.assertEqual(code, 409)
        self.assertIn("текущий пароль", d["error"])
        self.assertEqual(ucall("profile", {**prof, "email": new_email, "current_password": "WrongPass1"})[0], 409)
        self.assertEqual(ucall("profile", {**prof, "new_password": "NewPassw0rd", "new_password2": "Other1234",
                                           "current_password": "Passw0rd1"})[0], 422)
        code, d = ucall("profile", {**prof, "email": new_email, "current_password": "Passw0rd1",
                                    "new_password": "NewPassw0rd", "new_password2": "NewPassw0rd"})
        self.assertEqual(code, 200, d)
        self.assertEqual(ucall("me")[1]["account"]["email"], new_email)
        self.assertEqual(ocall_login := Client(self.base).req(api, {"action": "login", "email": email,
                                                                    "password": "Passw0rd1"})[0], 409)
        self.assertEqual(Client(self.base).req(api, {"action": "login", "email": new_email,
                                                     "password": "NewPassw0rd"})[0], 200)
        self.assertEqual(ucall("profile", {**prof, "email": "guest@example.com",
                                           "current_password": "NewPassw0rd"})[0], 409)   # e-mail занят
        code, d = ucall("book", {**base, "phone": "123", "agree": ""})
        self.assertEqual(code, 422)
        self.assertIn("phone", d["fields"])
        self.assertIn("agree", d["fields"])
        code, d = ucall("book", base)
        self.assertEqual(code, 201, d)
        pc = d["booking"]["public_code"]
        code, d = ucall("my_bookings")
        self.assertIn(pc, [b["public_code"] for b in d["bookings"]])
        self.assertEqual(ucall("booking", code=pc)[1]["booking"]["status"], "created")
        # другой гость не видит и не может оплатить чужую бронь
        other = Client(self.base)
        ocall = caller(other)
        self.assertEqual(ocall("login", {"email": "guest@example.com", "password": "Guest2026"})[0], 200)
        code, d = ocall("booking", code=pc)
        self.assertEqual(code, 409)
        self.assertIn("не найдена", d["error"])
        self.assertEqual(ocall("pay", {"code": pc})[0], 409)
        # БП-9: постоянный гость (скидка 10%) + промокод — применяется наибольшая скидка, не обе сразу
        base_total = float(next(r for r in call("search", check_in=ci, check_out=co, guests=2)[1]["results"] if r["category_id"] == 2)["total"])
        sok = {**base, "doc_number": "4010 123456", "last_name": "Соколов", "first_name": "Игорь",
               "birth_date": "1985-03-14", "phone": "+79111234567", "email": "sokolov@mail.ru"}
        for promo, pct, source in (("WELCOME10", 10, "loyalty"), ("WINTER15", 15, "promo")):
            res = next(r for r in ocall("search", check_in=ci, check_out=co, guests=2, promo=promo)[1]["results"]
                       if r["category_id"] == 2)
            self.assertEqual((float(res["promo_pct"]), res["discount_source"]), (pct, source), promo)
            self.assertAlmostEqual(float(res["total_after"]), base_total * (1 - pct / 100), places=2)
            code, d = ocall("book", {**sok, "promo": promo})
            self.assertEqual(code, 201, d)
            self.assertAlmostEqual(float(d["booking"]["total"]), float(res["total_after"]), places=2)
            self.assertEqual(ocall("cancel", {"code": d["booking"]["public_code"]})[0], 200)
        # владелец оплачивает и отменяет
        code, d = ucall("pay", {"code": pc})
        self.assertEqual(code, 200, d)
        code, d = ucall("booking", code=pc)
        self.assertEqual(d["booking"]["status"], "confirmed")
        self.assertEqual(float(d["booking"]["balance"]), 0.0)
        paid = float(d["booking"]["paid"])
        code, d = ucall("cancel", {"code": pc})
        self.assertEqual(code, 200, d)
        # оплата онлайн возвращается автоматически (за вычетом удержания по БП-7)
        self.assertAlmostEqual(float(d["refunded"]) + float(d["penalty"]), paid, places=2)
        self.assertIn("Возвращено", d["message"])
        b = ucall("booking", code=pc)[1]["booking"]
        self.assertEqual((b["status"], float(b["balance"])), ("cancelled", 0.0))
        self.assertAlmostEqual(float(b["refunded"]), float(d["refunded"]), places=2)
        # демо-гость: вход, список броней, отзыв по завершённому проживанию
        self.assertEqual(ocall("login", {"email": "guest@example.com", "password": "bad"})[0], 409)
        code, d = ocall("me")
        self.assertEqual(d["account"]["email"], "guest@example.com")
        done = [b for b in ocall("my_bookings")[1]["bookings"] if b["status"] == "completed"]
        self.assertTrue(done)
        results = [ocall("review", {"code": b["public_code"], "rating": 5, "title": "Отлично",
                                    "body": "Всё понравилось, спасибо персоналу!"})[0] for b in done]
        if 200 not in results:      # повторный прогон: отзывы уже оставлены
            msg = ocall("review", {"code": done[0]["public_code"], "rating": 5, "title": "Отлично",
                                   "body": "Всё понравилось, спасибо персоналу!"})[1]["error"]
            self.assertIn("уже оставлен", msg)
        self.assertEqual(call("contact", {"name": "Тест", "email": "t@example.com", "subject": "Вопрос",
                                          "body": "Есть ли парковка для автобуса?"})[0], 200)
        self.assertEqual(call("subscribe", {"email": "news@example.com"})[0], 200)
        self.assertEqual(ucall("logout", {})[0], 200)
        self.assertIsNone(ucall("me")[1]["account"])
        self.assertEqual(ucall("booking", code=pc)[0], 401)
        # роль hotel_public не имеет прямого доступа к таблицам и не может вызвать функции брони без сеанса
        import psycopg
        with pg_connect("public") as pg:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                pg.execute("SELECT * FROM hotel.guest LIMIT 1")
            with self.assertRaises(psycopg.errors.RaiseException):
                pg.execute("SELECT hotel.fn_public_pay(%s, '+79007770011', NULL)", (pc,))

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
        self.assertEqual(mgr.req("/cgi-bin/content.py", {"tab": "news", "title": "Тестовая новость (черновик)",
                                                         "body": "Текст новости"})[0], 303)
        self.assertNotIn("Тестовая новость", Client(self.base).req("/cgi-bin/public_api.py",
                                                                   params={"action": "news"})[2])
        # поиск брони по коду, который называет гость
        rec2 = self.client("reception", "Reception2026")
        some = rec2.json("/cgi-bin/bookings.py")[1]["bookings"][0]
        found = rec2.json("/cgi-bin/bookings.py", q=some["public_code"].lower())[1]["bookings"]
        self.assertEqual([b["booking_id"] for b in found], [some["booking_id"]])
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
