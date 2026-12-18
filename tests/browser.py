"""Navegador mínimo y servidor temporal para los flujos web. Solo bases de prueba generadas localmente."""
import os
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import uuid4

import pyotp

if not re.fullmatch(r"hora_test_[0-9a-f]{32}", os.environ["PGDATABASE"]):
    sys.exit("Se requiere una base temporal")

BASE = "http://127.0.0.1:8902"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
password = uuid4().hex


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


opener = build_opener(NoRedirect)


class Browser:
    def __init__(self):
        self.cookies = {}
        self.csrf = None

    @property
    def cookie(self):
        return f"__Host-hora={self.cookies['__Host-hora']}" if "__Host-hora" in self.cookies else None

    def go(self, path, data=None, status=200, upload=None, headers=None):
        head = dict(headers or {})
        body = None
        if upload is not None:
            boundary = uuid4().hex
            parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                     for k, v in (data or {}).items()]
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="archivo"; filename="e.csv"\r\n'
                         f'Content-Type: text/csv\r\n\r\n{upload}\r\n--{boundary}--\r\n')
            body = "".join(parts).encode()
            head["Content-Type"] = "multipart/form-data; boundary=" + boundary
        elif data is not None:
            body = urlencode(data, doseq=True).encode()
            head["Content-Type"] = "application/x-www-form-urlencoded"
        if body is not None:
            head.setdefault("Origin", BASE)
        if self.cookies:
            head["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        try:
            response = opener.open(Request(BASE + path, body, head), timeout=10)
        except HTTPError as error:
            response = error
        with response:
            text = response.read().decode()
            assert response.status == status, (path, status, response.status, text[:400])
            assert password not in text
            for cookie in response.headers.get_all("Set-Cookie") or []:
                name, _, value = cookie.split(";")[0].partition("=")
                if value in ("", '""') or "Max-Age=0" in cookie:
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = value
                same = "lax" if name == "__Host-hora-recordar" else "strict"
                assert "HttpOnly" in cookie and f"SameSite={same}" in cookie and "Secure" in cookie, cookie
                assert password not in cookie
            found = re.search(r'name="csrf" value="([0-9a-f]{64})"', text)
            if found:
                self.csrf = found.group(1)
            return response, text

    def post(self, path, data=None, status=303, **kw):
        return self.go(path, {"csrf": self.csrf, **(data or {})}, status, **kw)

    def login(self, company, user, seed, status=303, remember=False):
        return self.go("/entrar", dict(empresa=company, usuario=user, password=password,
                                       otp=pyotp.TOTP(seed).now(), **({"recordar": "1"} if remember else {})),
                       status)


def location(response):
    return response.headers["Location"]


def option(text, label):
    return re.search(rf'<option value="({UUID})">{re.escape(label)}', text).group(1)


def serve(*flows):
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8902", "--no-access-log"])
    try:
        for _ in range(60):
            try:
                with urlopen(BASE + "/health", timeout=2):
                    break
            except URLError:
                time.sleep(.2)
        for flow in flows:
            flow()
    finally:
        process.terminate()
        process.wait(timeout=10)
