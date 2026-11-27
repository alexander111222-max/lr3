"""Отладочный web-сервер с поддержкой CGI/1.1 (замена Apache на машине разработчика под Windows).

    python server/run_server.py [--port 8080] [--host 127.0.0.1]

* /static/..., /index.html  — статические файлы каталога www/ (DocumentRoot);
* /cgi-bin/<имя>.py[/PATH_INFO][?QUERY_STRING] — запуск CGI-сценария отдельным процессом
  интерпретатора Python с переменными окружения CGI/1.1; тело POST передаётся в stdin,
  ответ (заголовки + пустая строка + тело) читается из stdout — так же, как это делает
  модуль mod_cgi web-сервера Apache.
В эксплуатации используется Apache 2.4 (см. server/apache-hotel.conf).
"""
import argparse
import mimetypes
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
DOC_ROOT = ROOT / "www"
CGI_DIR = ROOT / "cgi-bin"
SERVER_SOFTWARE = f"HotelDevCGI/1.0 Python/{sys.version.split()[0]}"
PASS_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOTEL_CONFIG", "PYTHONPATH", "TZ", "LANG",
            "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "PYTHONUSERBASE", "VIRTUAL_ENV")  # user site-packages


class Handler(BaseHTTPRequestHandler):
    server_version = SERVER_SOFTWARE
    sys_version = ""

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def do_HEAD(self):
        self.dispatch()

    def dispatch(self):
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        if path.startswith("/cgi-bin/"):
            return self.run_cgi(path, parts.query)
        return self.send_static(path)

    # --- статические файлы ------------------------------------------------
    def send_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        target = (DOC_ROOT / path.lstrip("/")).resolve()
        if DOC_ROOT not in target.parents or not target.is_file():
            return self.send_error(404, "Not Found")
        data = target.read_bytes()
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    # --- CGI ----------------------------------------------------------------
    def run_cgi(self, path, query):
        rest = path[len("/cgi-bin/"):]
        name, _, path_info = rest.partition("/")
        script = (CGI_DIR / name).resolve()
        if script.parent != CGI_DIR or script.suffix != ".py" or not script.is_file():
            return self.send_error(404, "CGI script not found")

        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length > 0 else b""
        env = {k: os.environ[k] for k in PASS_ENV if k in os.environ}
        host, port = self.server.server_address[:2]
        env.update({
            "GATEWAY_INTERFACE": "CGI/1.1",
            "SERVER_SOFTWARE": SERVER_SOFTWARE,
            "SERVER_NAME": self.headers.get("Host", host).split(":")[0],
            "SERVER_PORT": str(port),
            "SERVER_PROTOCOL": self.request_version,
            "DOCUMENT_ROOT": str(DOC_ROOT),
            "REQUEST_METHOD": self.command,
            "SCRIPT_NAME": f"/cgi-bin/{name}",
            "SCRIPT_FILENAME": str(script),
            "PATH_INFO": "/" + path_info if path_info else "",
            "PATH_TRANSLATED": str(DOC_ROOT / path_info) if path_info else "",
            "QUERY_STRING": query,
            "REQUEST_URI": self.path,
            "REMOTE_ADDR": self.client_address[0],
            "REMOTE_PORT": str(self.client_address[1]),
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(length) if length else "",
            "PYTHONIOENCODING": "utf-8",
        })
        for key, value in self.headers.items():          # HTTP_* — заголовки запроса клиента
            k = "HTTP_" + key.upper().replace("-", "_")
            if k not in ("HTTP_CONTENT_TYPE", "HTTP_CONTENT_LENGTH"):
                env[k] = value
        try:
            proc = subprocess.run([sys.executable, str(script)], input=body, env=env, cwd=str(CGI_DIR),
                                  capture_output=True, timeout=30)
        except subprocess.TimeoutExpired:
            return self.send_error(504, "CGI script timeout")
        if proc.stderr:
            sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
        self.send_cgi_output(proc.stdout)

    def send_cgi_output(self, out):
        sep = out.find(b"\r\n\r\n")
        sep_len = 4
        if sep < 0:
            sep, sep_len = out.find(b"\n\n"), 2
        if sep < 0:
            return self.send_error(500, "Malformed CGI header")     # нет пустой строки после заголовков
        head, body = out[:sep].decode("utf-8", "replace"), out[sep + sep_len:]
        status, headers = "200 OK", []
        for line in head.splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            v = v.strip()
            if k.lower() == "status":
                status = v
            else:
                headers.append((k, v))
                if k.lower() == "location" and status.startswith("200"):
                    status = "302 Found"
        code, _, reason = status.partition(" ")
        self.send_response(int(code), reason or None)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def serve(host="127.0.0.1", port=8080):
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"АИС «Гостиница»: http://{host}:{port}/   (Ctrl+C — остановка)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args()
    serve(a.host, a.port)
