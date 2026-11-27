"""Общая точка входа CGI-сценария.

run(handler, roles) выполняет:
  1) разбор запроса (cgi_io.Request);
  2) подключение к PostgreSQL под ролью hotel_web;
  3) проверку сеанса по cookie HOTELSID (хранимая функция fn_session_user) и роли сотрудника;
  4) вызов обработчика handler(ctx) -> Response;
  5) преобразование ошибок в страницы 400/403/500 (или JSON при format=json).
"""
import sys
import traceback

import psycopg

from . import db, html
from .cgi_io import BadRequest, Request, Response, json_response, redirect
from .config import debug_enabled
from .validate import ValidationError

SESSION_COOKIE = "HOTELSID"


class Forbidden(Exception):
    pass


class NotFound(Exception):
    pass


class Ctx:
    def __init__(self, req, conn, user, token):
        self.req = req
        self.conn = conn
        self.user = user
        self.token = token

    def page(self, title, body, **kw):
        kw.setdefault("msg", self.req.get("msg") or None)
        if self.user:
            kw["unread"] = db.one(self.conn, """SELECT count(*) AS n FROM notification
                WHERE read_at IS NULL AND (employee_id = %s OR role = %s::employee_role)""",
                                  (self.user["employee_id"], self.user["role"]))["n"]
            kw["script"] = self.req.script.rsplit("/", 1)[-1]
        return Response(html.page(title, body, self.user, **kw))

    def require(self, *roles):
        if self.user["role"] not in roles:
            raise Forbidden()


def _error(req, user, status, title, message, details=None):
    if req is not None and req.wants_json:
        return json_response({"ok": False, "error": message}, status=status)
    body = html.alert(message)
    if details:
        body += f"<pre class=\"trace\">{html.esc(details)}</pre>"
    return Response(html.page(title, body, user, script=""), status=status)


def run(handler, roles=None, public=False):
    req = user = conn = None
    try:
        req = Request()
        conn = db.connect("web")
        token = req.cookies.get(SESSION_COOKIE)
        if token:
            user = db.one(conn, "SELECT * FROM fn_session_user(%s)", (token,))
        if not public:
            if user is None:
                resp = (json_response({"ok": False, "error": "Требуется вход в систему"}, "401 Unauthorized")
                        if req.wants_json else redirect(html.url("login.py", next=req.env.get("REQUEST_URI"))))
                resp.write()
                return
            db.set_app_user(conn, user["login"])
            if roles and user["role"] not in roles:
                raise Forbidden()
        resp = handler(Ctx(req, conn, user, token))
    except BadRequest as e:
        resp = _error(req, user, "400 Bad Request", "Некорректный запрос", str(e))
    except ValidationError as e:
        resp = _error(req, user, "422 Unprocessable Entity", "Ошибка в данных", str(e))
    except db.UserError as e:
        resp = _error(req, user, "409 Conflict", "Операция отклонена", str(e))
    except Forbidden:
        resp = _error(req, user, "403 Forbidden", "Доступ запрещён",
                      "Функция недоступна для вашей роли (разграничение доступа, ФТ-32)")
    except NotFound as e:
        resp = _error(req, user, "404 Not Found", "Не найдено", str(e) or "Запрошенный объект не найден")
    except psycopg.OperationalError as e:
        resp = _error(req, user, "503 Service Unavailable", "СУБД недоступна",
                      "Не удалось подключиться к серверу баз данных", str(e) if debug_enabled() else None)
    except Exception:
        tb = traceback.format_exc()
        print(tb, file=sys.stderr)                # попадает в журнал ошибок web-сервера (ErrorLog)
        resp = _error(req, user, "500 Internal Server Error", "Внутренняя ошибка",
                      "Внутренняя ошибка сервера", tb if debug_enabled() else None)
    finally:
        if conn is not None:
            conn.close()
    resp.write()
