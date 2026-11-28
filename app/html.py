"""Формирование HTML-страниц ответа CGI-сервиса.

Разметка семантическая, без встроенных стилей: оформление задаётся файлом
www/static/style.css и сценариями www/static/app.js (зона ответственности
специалиста по дизайну GUI). Все значения из БД и запроса экранируются.
"""
from datetime import date, datetime
from decimal import Decimal
from html import escape
from urllib.parse import urlencode

from . import labels

STAFF = ("receptionist", "manager", "sysadmin")
ALL = ("receptionist", "maid", "engineer", "manager", "sysadmin")
MGMT = ("manager", "sysadmin")
# разделы меню: (группа, [(сценарий, пункт, роли, значок)])
NAV = [
    ("Служба приёма", [
        ("index.py", "Шахматка", STAFF, "▦"),
        ("search.py", "Поиск и бронирование", STAFF, "⌕"),
        ("bookings.py", "Брони", STAFF, "☰"),
        ("guests.py", "Гости", STAFF, "☺"),
        ("cash.py", "Касса", STAFF, "₽"),
    ]),
    ("Хозяйство и техслужба", [
        ("cleaning.py", "Уборка", ("receptionist", "maid", "manager", "sysadmin"), "✓"),
        ("lostfound.py", "Бюро находок", ("receptionist", "maid", "manager", "sysadmin"), "◈"),
        ("inventory.py", "Склад", ("maid", "manager", "sysadmin"), "▤"),
        ("maintenance.py", "Заявки на ремонт", ALL, "⚒"),
    ]),
    ("Управление", [
        ("reports.py", "Отчёты", MGMT, "◔"),
        ("pricing.py", "Тарифы и акции", MGMT, "%"),
        ("content.py", "Сайт и отзывы", MGMT, "✎"),
        ("staff.py", "Персонал и смены", MGMT, "♟"),
    ]),
    ("Система", [
        ("admin.py", "Администрирование", ("sysadmin",), "⚙"),
        ("server.py", "Данные сервера", ("sysadmin",), "ⓘ"),
    ]),
]
HOME = {"maid": "cleaning.py", "engineer": "maintenance.py"}


def esc(v):
    return "" if v is None else escape(str(v), quote=True)


def rub(v):
    """Сумма для текстовых сообщений: «11 050 ₽», «1 234,50 ₽» (неразрывные пробелы)."""
    d = Decimal(v or 0)
    s = f"{d:,.0f}" if d == d.to_integral_value() else f"{d:,.2f}"
    return s.replace(",", " ").replace(".", ",") + " ₽"


def money(v):
    if v is None:
        return ""
    s = f"{Decimal(v):,.2f}".replace(",", " ").replace(".", ",")
    return f"{s}&nbsp;₽"


def dt(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    return esc(v)


def url(script, **params):
    params = {k: v for k, v in params.items() if v not in (None, "")}
    return f"{script}?{urlencode(params)}" if params else script


def link(href, text, cls=None):
    c = f' class="{cls}"' if cls else ""
    return f'<a href="{esc(href)}"{c}>{esc(text)}</a>'


def badge(kind, value):
    mapping = {"room": labels.ROOM_STATUS, "booking": labels.BOOKING_STATUS, "task": labels.TASK_STATUS,
               "invoice": labels.INVOICE_STATUS, "req": labels.REQUEST_STATUS, "prio": labels.PRIORITY,
               "review": labels.REVIEW_STATUS, "lf": labels.LF_STATUS, "mail": labels.MAIL_STATUS}[kind]
    return f'<span class="badge {kind}-{esc(value)}">{esc(mapping.get(value, value))}</span>'


def table(headers, rows, cls="data", empty="Нет данных"):
    if not rows:
        return f'<p class="empty">{esc(empty)}</p>'
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    # data-label — подпись столбца для карточного вида таблицы на телефоне
    body = "".join("<tr>" + "".join(f'<td data-label="{esc(h)}">{c}</td>' for h, c in zip(headers, r)) + "</tr>"
                   for r in rows)
    # обёртка с горизонтальной прокруткой: широкая таблица не растягивает страницу
    return f'<div class="table-wrap"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def kpis(items):
    return '<div class="kpis">' + "".join(f'<div class="kpi"><b>{v}</b><span>{esc(k)}</span></div>' for k, v in items) + "</div>"


def dl(pairs):
    return '<dl class="props">' + "".join(f"<dt>{esc(k)}</dt><dd>{v}</dd>" for k, v in pairs) + "</dl>"


def input_(name, value="", type_="text", **attrs):
    a = "".join(f' {k.rstrip("_").replace("_", "-")}' if v is True else f' {k.rstrip("_").replace("_", "-")}="{esc(v)}"'
                for k, v in attrs.items() if v is not None and v is not False)
    return f'<input type="{type_}" name="{esc(name)}" id="f-{esc(name)}" value="{esc(value)}"{a}>'


def select(name, options, selected=None, empty=None, **attrs):
    a = "".join(f' {k.rstrip("_")}="{esc(v)}"' for k, v in attrs.items() if v is not None)
    opts = f'<option value="">{esc(empty)}</option>' if empty is not None else ""
    for value, text in options.items():
        sel = " selected" if str(value) == str(selected) else ""
        opts += f'<option value="{esc(value)}"{sel}>{esc(text)}</option>'
    return f'<select name="{esc(name)}" id="f-{esc(name)}"{a}>{opts}</select>'


def field(label, control, name=None, errors=None):
    err = (errors or {}).get(name) if name else None
    msg = f'<span class="field-error">{esc(err)}</span>' if err else ""
    cls = "field has-error" if err else "field"
    return f'<div class="{cls}"><label for="f-{esc(name or "")}">{esc(label)}</label>{control}{msg}</div>'


def form(action, inner, method="post", submit="Сохранить", cls="form", confirm=None):
    c = f' data-confirm="{esc(confirm)}"' if confirm else ""
    btn = f'<button type="submit">{esc(submit)}</button>' if submit else ""
    return f'<form action="{esc(action)}" method="{method}" class="{cls}"{c}>{inner}{btn}</form>'


def hidden(name, value):
    return f'<input type="hidden" name="{esc(name)}" value="{esc(value)}">'


def alert(text, kind="error"):
    return f'<div class="alert alert-{kind}" role="alert">{esc(text)}</div>' if text else ""


def errors_box(errors):
    if not errors:
        return ""
    items = "".join(f"<li>{esc(e)}</li>" for e in errors.values())
    return f'<div class="alert alert-error" role="alert"><b>Проверьте введённые данные:</b><ul>{items}</ul></div>'


def page(title, body, user=None, msg=None, error=None, status_code=None, unread=0, script=""):
    if not user:
        return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — АИС «Гостиница»</title><link rel="stylesheet" href="/static/style.css">
<script src="/static/app.js" defer></script></head>
<body class="auth"><main class="auth-box"><a class="auth-logo" href="/">НБ</a><h1>{esc(title)}</h1>
{alert(msg, "ok")}{alert(error)}{body}<p class="muted small"><a href="/">← На сайт гостиницы</a></p></main></body></html>"""
    groups = ""
    for group, items in NAV:
        links = "".join(
            f'<a class="nav-item{" active" if script == href else ""}" href="{href}"><span class="ico">{ico}</span>{esc(text)}</a>'
            for href, text, roles, ico in items if user["role"] in roles)
        if links:
            groups += f'<div class="nav-group"><div class="nav-title">{esc(group)}</div>{links}</div>'
    bell = (f'<a class="bell" href="notifications.py" title="Уведомления">🔔'
            f'{f"<span class=count>{unread}</span>" if unread else ""}</a>')
    initials = "".join(w[0] for w in user["full_name"].split()[:2])
    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} — АИС «Гостиница»</title>
<link rel="stylesheet" href="/static/style.css">
<script src="/static/app.js" defer></script>
</head>
<body class="portal">
<aside class="sidebar" id="sidebar">
  <a href="/cgi-bin/{HOME.get(user["role"], "index.py")}" class="logo"><span class="logo-mark">НБ</span>
    <span>Невский берег<small>портал сотрудников</small></span></a>
  <nav>{groups}</nav>
  <div class="sidebar-foot">
    <a class="nav-item" href="notifications.py"><span class="ico">🔔</span>Уведомления{f" ({unread})" if unread else ""}</a>
    <a class="nav-item logout-item" href="logout.py"><span class="ico">⎋</span>Выйти из системы</a>
  </div>
</aside>
<div class="shell">
<header class="topline">
  <button class="menu-btn" type="button" data-toggle-sidebar aria-label="Меню">☰</button>
  <h1>{esc(title)}</h1>
  <div class="user">{bell}<span class="avatar">{esc(initials)}</span>
    <span class="who">{esc(user["full_name"])}<small>{esc(labels.ROLE[user["role"]])}</small></span>
    <a href="logout.py" class="btn-logout" title="Завершить сеанс">⎋ Выйти</a></div>
</header>
<main class="content">
{alert(msg, "ok")}{alert(error)}
{body}
</main>
<footer class="site-footer">Сформировано CGI-сервисом {dt(datetime.now())}</footer>
</div>
</body>
</html>"""
