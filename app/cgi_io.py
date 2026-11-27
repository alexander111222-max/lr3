"""Протокол CGI/1.1: разбор запроса и формирование ответа.

Модуль cgi стандартной библиотеки удалён в Python 3.13, поэтому разбор выполняется
вручную по спецификации CGI (методические указания, раздел 8):
  * REQUEST_METHOD = GET  -> данные в переменной окружения QUERY_STRING;
  * REQUEST_METHOD = POST -> CONTENT_LENGTH байт из stdin (application/x-www-form-urlencoded
    или application/json), дополнительно анализируется QUERY_STRING;
  * значения декодируются из URL-кодировки (%HH, '+' -> пробел).
Ответ: заголовки (Status, Content-Type, Location, Set-Cookie), пустая строка, тело.
"""
import json
import os
import sys
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

MAX_BODY = 64 * 1024        # ограничение размера тела запроса (защита от переполнения/DoS)


class BadRequest(Exception):
    pass


class Request:
    def __init__(self, environ=None, stdin=None):
        env = environ if environ is not None else os.environ
        self.env = env
        self.method = env.get("REQUEST_METHOD", "GET").upper()
        self.script = env.get("SCRIPT_NAME", "")
        self.remote_addr = env.get("REMOTE_ADDR") or None
        self.query = parse_qs(env.get("QUERY_STRING", ""), keep_blank_values=True, encoding="utf-8")
        self.form = {}
        self.json = None
        if self.method == "POST":
            self._read_body(env, stdin if stdin is not None else sys.stdin.buffer)
        cookie = SimpleCookie()
        try:
            cookie.load(env.get("HTTP_COOKIE", ""))
        except Exception:
            pass
        self.cookies = {k: m.value for k, m in cookie.items()}

    def _read_body(self, env, stream):
        try:
            length = int(env.get("CONTENT_LENGTH") or 0)
        except ValueError:
            raise BadRequest("Некорректный CONTENT_LENGTH")
        if length < 0 or length > MAX_BODY:
            raise BadRequest("Слишком большой запрос")
        raw = stream.read(length) if length else b""
        ctype = env.get("CONTENT_TYPE", "").split(";")[0].strip().lower()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise BadRequest("Данные запроса должны быть в кодировке UTF-8")
        if ctype == "application/json":
            try:
                self.json = json.loads(text or "null")
            except json.JSONDecodeError:
                raise BadRequest("Некорректный JSON")
            if isinstance(self.json, dict):
                self.form = {k: [v if isinstance(v, str) else json.dumps(v) if isinstance(v, (dict, list))
                                 else "" if v is None else str(v)] for k, v in self.json.items()}
        elif ctype in ("application/x-www-form-urlencoded", ""):
            self.form = parse_qs(text, keep_blank_values=True, encoding="utf-8")
        else:
            raise BadRequest(f"Неподдерживаемый тип содержимого: {ctype}")

    def get(self, name, default=""):
        """Значение параметра: сначала из тела POST, затем из QUERY_STRING."""
        for src in (self.form, self.query):
            if name in src and src[name]:
                return src[name][0].strip()
        return default

    def getlist(self, name):
        return self.form.get(name) or self.query.get(name) or []

    @property
    def wants_json(self):
        return self.get("format") == "json" or "application/json" in self.env.get("HTTP_ACCEPT", "")


class Response:
    def __init__(self, body=b"", status="200 OK", content_type="text/html; charset=utf-8", headers=None):
        self.body = body.encode("utf-8") if isinstance(body, str) else body
        self.status = status
        self.headers = [("Content-Type", content_type)] + list(headers or [])

    def add_header(self, name, value):
        self.headers.append((name, value))
        return self

    def set_cookie(self, name, value, max_age=None, path="/"):
        parts = [f"{name}={value}", f"Path={path}", "HttpOnly", "SameSite=Lax"]
        if max_age is not None:
            parts.append(f"Max-Age={max_age}")
        return self.add_header("Set-Cookie", "; ".join(parts))

    def write(self, out=None):
        out = out or sys.stdout.buffer
        head = [f"Status: {self.status}"] + [f"{k}: {v}" for k, v in self.headers]
        head += ["Cache-Control: no-store", "X-Content-Type-Options: nosniff",
                 f"Content-Length: {len(self.body)}"]
        out.write(("\r\n".join(head) + "\r\n\r\n").encode("utf-8"))   # пустая строка отделяет заголовки
        out.write(self.body)
        out.flush()


def redirect(location, status="303 See Other"):
    return Response(b"", status=status).add_header("Location", location)


def json_response(data, status="200 OK"):
    body = json.dumps(data, ensure_ascii=False, default=str, indent=1)
    return Response(body, status=status, content_type="application/json; charset=utf-8")
