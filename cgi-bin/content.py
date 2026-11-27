#!/usr/bin/env python3
"""Сайт и отзывы (менеджер): модерация отзывов, ответы на обращения, новости, FAQ, подписчики."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import crud, db, html, labels
from app.cgi_io import redirect
from app.crud import Crud, Field
from app.html import MGMT, esc
from app.validate import Validator
from app.web import run

NEWS = Crud("news", "Новости", "news", "news_id", [
    Field("title", "Заголовок", max_len=150), Field("body", "Текст", "textarea", max_len=5000),
    Field("is_published", "Опубликована", "bool", required=False),
], order="published_at DESC")
FAQ = Crud("faq", "Вопросы и ответы", "faq", "faq_id", [
    Field("question", "Вопрос", max_len=200), Field("answer", "Ответ", "textarea", max_len=3000),
    Field("sort_order", "Порядок", "int", min_value=1, max_value=999),
    Field("is_published", "Опубликован", "bool", required=False),
], order="sort_order", can_delete=True)
TABS = [("reviews", "Отзывы"), ("messages", "Обращения"), ("news", "Новости"), ("faq", "FAQ"), ("subscribers", "Подписчики")]


def handler(ctx):
    req, conn, emp = ctx.req, ctx.conn, ctx.user["employee_id"]
    tab = req.get("tab") or "reviews"
    if req.method == "POST":
        v = Validator(req)
        if tab == "reviews":
            rid = v.integer("review_id", "Отзыв", min_value=1, max_value=10**9)
            status = v.choice("status", "Статус", labels.REVIEW_STATUS)
            reply = v.string("reply", "Ответ", required=False, max_len=2000)
            v.done()
            db.call(conn, "SELECT fn_review_moderate(%s, %s, %s, %s)", (rid, status, reply, emp))
            msg = "Отзыв обновлён"
        elif tab == "messages":
            mid = v.integer("message_id", "Обращение", min_value=1, max_value=10**9)
            answer = v.string("answer", "Ответ", max_len=3000, min_len=5)
            v.done()
            db.call(conn, "SELECT fn_contact_answer(%s, %s, %s)", (mid, answer, emp))
            msg = "Ответ отправлен (поставлен в очередь писем)"
        elif tab == "news":
            msg = NEWS.handle(ctx, "content.py")
            if not req.get("id"):
                db.call(conn, "UPDATE news SET author_id = %s WHERE news_id = (SELECT max(news_id) FROM news)", (emp,))
        else:
            msg = FAQ.handle(ctx, "content.py")
        return redirect(html.url("content.py", tab=tab, msg=msg))

    counts = db.one(conn, """SELECT (SELECT count(*) FROM review WHERE status = 'pending') AS r,
                                    (SELECT count(*) FROM contact_message WHERE status <> 'done') AS m""")
    titles = [(k, t + (f" ({counts['r']})" if k == "reviews" and counts["r"] else "")
               + (f" ({counts['m']})" if k == "messages" and counts["m"] else "")) for k, t in TABS]
    body = crud.tabs("content.py", titles, tab)

    if tab == "reviews":
        rows = db.rows(conn, """SELECT r.*, b.public_code, g.last_name || ' ' || g.first_name AS guest
                                  FROM review r JOIN booking b USING (booking_id) JOIN guest g USING (guest_id)
                                 ORDER BY r.status = 'pending' DESC, r.created_at DESC LIMIT 60""")
        avg = db.one(conn, "SELECT round(avg(rating), 2) a, count(*) n FROM review WHERE status = 'published'")
        body += html.kpis([("Средняя оценка", avg["a"] or "—"), ("Опубликовано", avg["n"]),
                           ("На модерации", counts["r"])])
        for r in rows:
            body += (f'<div class="panel"><div class="stars">{"★" * r["rating"]}{"☆" * (5 - r["rating"])}</div>'
                     f'<h3>{esc(r["title"])} {html.badge("review", r["status"])}</h3><p>{esc(r["body"])}</p>'
                     f'<p class="muted small">{esc(r["guest"])} · бронь {esc(r["public_code"])} · {html.dt(r["created_at"])}</p>'
                     + html.form("content.py", html.hidden("tab", "reviews") + html.hidden("review_id", r["review_id"])
                                 + html.field("Статус", html.select("status", labels.REVIEW_STATUS,
                                                                    "published" if r["status"] == "pending" else r["status"]))
                                 + html.field("Ответ гостиницы", f'<textarea name="reply" maxlength="2000" rows="2">'
                                                                 f'{esc(r["reply"])}</textarea>'),
                                 submit="Сохранить", cls="form") + "</div>")
    elif tab == "messages":
        rows = db.rows(conn, "SELECT * FROM contact_message ORDER BY status = 'done', created_at DESC LIMIT 60")
        for m in rows:
            body += (f'<div class="panel"><h3>{esc(m["subject"])} {html.badge("req", m["status"])}</h3>'
                     f'<p>{esc(m["body"])}</p><p class="muted small">{esc(m["name"])} · {esc(m["email"])} '
                     f'{esc(m["phone"] or "")} · {html.dt(m["created_at"])}</p>')
            if m["status"] == "done":
                body += f'<p><b>Ответ:</b> {esc(m["answer"])}</p>'
            else:
                body += html.form("content.py", html.hidden("tab", "messages") + html.hidden("message_id", m["message_id"])
                                  + html.field("Ответ", '<textarea name="answer" required minlength="5" maxlength="3000" rows="3"></textarea>'),
                                  submit="Ответить", cls="form")
            body += "</div>"
    elif tab == "news":
        body += NEWS.render(ctx, "content.py")
    elif tab == "faq":
        body += FAQ.render(ctx, "content.py")
    else:
        rows = db.rows(conn, "SELECT * FROM newsletter_subscription ORDER BY subscribed_at DESC")
        body += html.table(["E-mail", "Подписан", "Активна"],
                           [[esc(s["email"]), html.dt(s["subscribed_at"]), "да" if s["is_active"] else "нет"] for s in rows])
    return ctx.page("Сайт и отзывы", body)


run(handler, roles=MGMT)
