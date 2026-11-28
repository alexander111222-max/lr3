#!/usr/bin/env python3
"""JSON-API публичного сайта гостиницы (для гостей). Подключение к СУБД — роль hotel_public,
которой доступны только функции гостевого портала и обезличенные представления v_public_*.

GET  ?action=info | catalog | reviews | news | faq | me | my_bookings
GET  ?action=search&check_in=&check_out=&guests=[&promo=]
GET  ?action=booking&code=
POST action=book | pay | cancel | review | profile | contact | subscribe | register | login | logout
Сеанс гостя — cookie GUESTSID (HttpOnly, SameSite=Lax).
Бронирование, оплата, отмена, отзыв и просмотр брони доступны только вошедшему гостю
и только для его собственных броней (проверяется также хранимыми функциями СУБД).
"""
import os
import sys
import traceback
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psycopg

from app import db, labels
from app.html import rub
from app.cgi_io import BadRequest, Request, json_response
from app.validate import ValidationError, Validator

COOKIE = "GUESTSID"
GET_ACTIONS = {"info", "catalog", "category", "reviews", "news", "faq", "me", "my_bookings", "search", "booking"}
POST_ACTIONS = {"book", "pay", "cancel", "review", "contact", "subscribe", "register", "login", "logout", "profile"}
AUTH_ACTIONS = {"book", "pay", "cancel", "review", "booking", "my_bookings", "profile"}


class AuthRequired(Exception):
    pass


def stay(v, today):
    ci = v.date("check_in", "Дата заезда", min_value=today, max_value=today + timedelta(days=730))
    co = v.date("check_out", "Дата выезда", min_value=today + timedelta(days=1), max_value=today + timedelta(days=760))
    if ci and co:
        v.check(co > ci, "check_out", "Дата выезда должна быть позже даты заезда")
        v.check((co - ci).days <= 30, "check_out", "Онлайн можно забронировать не более 30 суток")
    guests = v.integer("guests", "Число гостей", min_value=1, max_value=4)
    promo = v.string("promo", "Промокод", required=False, max_len=20, pattern=r"[A-Za-z0-9]{4,20}",
                     pattern_msg="Промокод: 4–20 латинских букв и цифр")
    return ci, co, guests, promo


def contact_params(v):
    code = v.string("code", "Номер брони", max_len=8, min_len=8, pattern=r"[A-Fa-f0-9]{8}",
                    pattern_msg="Номер брони — 8 символов, например 3F9A12BC")
    return code.upper() if code else None, None


def handle(req, conn, token):
    action = req.get("action")
    allowed = POST_ACTIONS if req.method == "POST" else GET_ACTIONS
    if action not in allowed:
        raise BadRequest("Неизвестное действие или неверный метод запроса")
    if action in AUTH_ACTIONS:
        account = db.one(conn, "SELECT * FROM fn_account_me(%s)", (token,)) if token else None
        if account is None:
            raise AuthRequired()
    v = Validator(req)
    today = date.today()

    if action == "info":
        info = {r["key"]: r["value"] for r in db.rows(conn, "SELECT * FROM v_public_info")}
        return {"info": info, "today": today}
    if action == "catalog":
        return {"categories": db.rows(conn, "SELECT * FROM v_public_catalog ORDER BY category_id")}
    if action == "category":
        cid = v.integer("id", "Категория", min_value=1, max_value=1000)
        v.done()
        cat = db.one(conn, "SELECT * FROM v_public_catalog WHERE category_id = %s", (cid,))
        if cat is None:
            raise db.UserError("Категория номера не найдена")
        reviews = db.rows(conn, "SELECT * FROM v_public_reviews WHERE category_id = %s ORDER BY created DESC LIMIT 20", (cid,))
        dist = {str(i): 0 for i in range(1, 6)}
        for r in db.rows(conn, "SELECT rating, count(*) AS n FROM v_public_reviews WHERE category_id = %s GROUP BY rating", (cid,)):
            dist[str(r["rating"])] = r["n"]
        others = db.rows(conn, "SELECT category_id, name, price_from, photos FROM v_public_catalog "
                               "WHERE category_id <> %s ORDER BY category_id", (cid,))
        return {"category": cat, "reviews": reviews, "distribution": dist, "others": others}
    if action == "reviews":
        rows = db.rows(conn, "SELECT * FROM v_public_reviews ORDER BY created DESC LIMIT 30")
        avg = round(sum(r["rating"] for r in rows) / len(rows), 1) if rows else None
        return {"reviews": rows, "average": avg}
    if action == "news":
        return {"news": db.rows(conn, "SELECT * FROM v_public_news ORDER BY published DESC LIMIT 10")}
    if action == "faq":
        return {"faq": db.rows(conn, "SELECT * FROM v_public_faq ORDER BY sort_order")}
    if action == "me":
        return {"account": db.one(conn, "SELECT * FROM fn_account_me(%s)", (token,))}
    if action == "my_bookings":
        return {"bookings": db.rows(conn, "SELECT * FROM fn_account_bookings(%s)", (token,))}

    if action == "search":
        ci, co, guests, promo = stay(v, today)
        v.done()
        with db.atomic(conn):
            rows = db.rows(conn, "SELECT * FROM fn_public_search(%s, %s, %s::smallint, %s, %s)",
                           (ci, co, guests, promo, token))
        return {"results": rows, "nights": (co - ci).days}

    if action == "booking":
        code, contact = contact_params(v)
        v.done()
        with db.atomic(conn):
            b = db.one(conn, "SELECT * FROM fn_public_booking(%s, %s, %s)", (code, contact, token))
        return {"booking": b}

    if action == "book":
        ci, co, guests, promo = stay(v, today)
        cat = v.integer("category_id", "Категория", min_value=1, max_value=100)
        last = v.person_name("last_name", "Фамилия")
        first = v.person_name("first_name", "Имя")
        middle = v.person_name("middle_name", "Отчество", required=False)
        birth = v.date("birth_date", "Дата рождения", min_value=date(1900, 1, 2), max_value=today - timedelta(days=14 * 365))
        doc_type = v.choice("doc_type", "Тип документа", labels.DOC_TYPE)
        doc = v.string("doc_number", "Номер документа", max_len=20, min_len=5, pattern=r"[0-9A-Za-zА-Яа-я \-]+",
                       pattern_msg="Номер документа: буквы, цифры, пробел, дефис")
        if doc_type == "passport_rf" and doc:
            digits = doc.replace(" ", "")
            v.check(len(digits) == 10 and digits.isdigit(), "doc_number", "Паспорт РФ: 10 цифр, например 4010 123456")
            doc = f"{digits[:4]} {digits[4:]}" if len(digits) == 10 else doc
        phone = v.phone("phone")
        email = v.email("email", required=True)
        wishes = v.string("wishes", "Пожелания", required=False, max_len=500)
        v.check(req.get("agree") in ("1", "true", "on"), "agree", "Необходимо согласие на обработку персональных данных")
        v.done()
        with db.atomic(conn):
            r = db.one(conn, "SELECT * FROM fn_public_book(%s,%s,%s::smallint,%s::smallint,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (ci, co, guests, cat, last, first, middle, birth, doc_type, doc, phone, email, promo, wishes, token))
        return {"booking": r, "message": "Бронирование создано. Оплатите первые сутки в течение 60 минут"}, "201 Created"

    if action in ("pay", "cancel"):
        code, contact = contact_params(v)
        v.done()
        if action == "pay":
            r = db.call(conn, "SELECT fn_public_pay(%s, %s, %s) AS amount", (code, contact, token))
            return {"message": f"Оплата {rub(r['amount'])} принята (демонстрационный платёж)", "amount": r["amount"]}
        with db.atomic(conn):
            r = db.one(conn, "SELECT * FROM fn_public_cancel(%s, %s, %s)", (code, contact, token))
        msg = "Бронирование отменено" + (f", удержано {rub(r['penalty'])} (БП-7)" if r["penalty"] else " без удержания")
        if r["refunded"]:
            msg += f". Возвращено {rub(r['refunded'])} на карту, с которой была оплата"
        return {"message": msg, "penalty": r["penalty"], "refunded": r["refunded"]}

    if action == "review":
        code, contact = contact_params(v)
        rating = v.integer("rating", "Оценка", min_value=1, max_value=5)
        title = v.string("title", "Заголовок", max_len=120, min_len=3)
        body = v.string("body", "Текст отзыва", max_len=2000, min_len=10)
        v.done()
        db.call(conn, "SELECT fn_review_add(%s, %s, %s, %s::smallint, %s, %s)", (code, contact, token, rating, title, body))
        return {"message": "Спасибо! Отзыв опубликуют после модерации"}

    if action == "contact":
        name = v.string("name", "Имя", max_len=100, min_len=2)
        email = v.email("email", required=True)
        phone = v.phone("phone", required=False)
        subject = v.string("subject", "Тема", max_len=150, min_len=3)
        body = v.string("body", "Сообщение", max_len=3000, min_len=10)
        v.done()
        db.call(conn, "SELECT fn_contact_add(%s, %s, %s, %s, %s)", (name, email, phone, subject, body))
        return {"message": "Сообщение отправлено. Мы ответим на указанный e-mail"}

    if action == "subscribe":
        email = v.email("email", required=True)
        v.done()
        db.call(conn, "SELECT fn_subscribe(%s)", (email,))
        return {"message": "Вы подписаны на новости и акции"}

    if action == "register":
        email = v.email("email", required=True)
        password = v.string("password", "Пароль", max_len=100, min_len=8)
        name = v.string("full_name", "Имя и фамилия", max_len=150, min_len=2)
        phone = v.phone("phone", required=False)
        v.done()
        r = db.call(conn, "SELECT fn_account_register(%s, %s, %s, %s) AS t", (email, password, name, phone))
        return {"message": "Учётная запись создана"}, "201 Created", r["t"]

    if action == "login":
        email = v.email("email", required=True)
        password = v.string("password", "Пароль", max_len=100)
        v.done()
        r = db.call(conn, "SELECT fn_account_login(%s, %s, %s) AS t", (email, password, req.remote_addr))
        if not r["t"]:
            raise db.UserError("Неверный e-mail или пароль")
        return {"message": "Вы вошли в личный кабинет"}, "200 OK", r["t"]

    if action == "profile":
        name = v.string("full_name", "Фамилия и имя", max_len=150, min_len=2)
        phone = v.phone("phone", required=False)
        email = v.email("email", required=True)
        current = v.string("current_password", "Текущий пароль", required=False, max_len=100)
        new_pwd = v.string("new_password", "Новый пароль", required=False, max_len=100, min_len=8)
        if new_pwd:
            v.check(new_pwd == req.get("new_password2"), "new_password2", "Пароли не совпадают")
        v.done()
        db.call(conn, "SELECT fn_account_update(%s, %s, %s, %s, %s, %s)", (token, name, phone, email, current, new_pwd))
        return {"message": "Данные профиля сохранены" + (", пароль изменён" if new_pwd else "")}

    if action == "logout":
        if token:
            db.call(conn, "SELECT fn_account_logout(%s)", (token,))
        return {"message": "Вы вышли из личного кабинета"}, "200 OK", ""


def main():
    req = conn = None
    try:
        req = Request()
        conn = db.connect("public")
        token = req.cookies.get(COOKIE)
        out = handle(req, conn, token)
        data, status, new_token = (out + (None,) * 2)[:3] if isinstance(out, tuple) else (out, "200 OK", None)
        resp = json_response({"ok": True, **data}, status or "200 OK")
        if new_token is not None:
            resp.set_cookie(COOKIE, new_token, max_age=7 * 86400 if new_token else 0)
    except AuthRequired:
        resp = json_response({"ok": False, "auth_required": True,
                              "error": "Войдите в личный кабинет или зарегистрируйтесь"}, "401 Unauthorized")
    except BadRequest as e:
        resp = json_response({"ok": False, "error": str(e)}, "400 Bad Request")
    except ValidationError as e:
        resp = json_response({"ok": False, "error": "Проверьте введённые данные", "fields": e.errors},
                             "422 Unprocessable Entity")
    except db.UserError as e:
        resp = json_response({"ok": False, "error": str(e)}, "409 Conflict")
    except psycopg.OperationalError:
        resp = json_response({"ok": False, "error": "Сервис временно недоступен"}, "503 Service Unavailable")
    except Exception:
        print(traceback.format_exc(), file=sys.stderr)
        resp = json_response({"ok": False, "error": "Внутренняя ошибка сервера"}, "500 Internal Server Error")
    finally:
        if conn is not None:
            conn.close()
    resp.write()


main()
