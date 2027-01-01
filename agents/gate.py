"""The password page for when the dashboard runs online. On your own PC, without APP_PASSWORD, it does nothing."""
import hashlib
import hmac
import time
from http.cookies import SimpleCookie
from urllib.parse import parse_qs

from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from . import config

COOKIE, DAYS, TRIES, WINDOW = "agent_team", 14, 8, 600
MIN_LENGTH = 12

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Agent team</title><style>*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:20px;background:#f3f6ff;color:#0b1b3f;font:17px/1.5 system-ui,sans-serif}
form{background:#fff;border:1px solid #d9dfef;border-radius:18px;padding:28px;width:min(380px,100%)}h1{font-size:24px;margin:0 0 18px}label{display:block;font-weight:600;margin-bottom:6px}
input,button{width:100%;font:inherit;padding:12px 14px;border-radius:10px;border:1px solid #aeb8d0}button{margin-top:14px;background:#2156f5;border-color:#2156f5;color:#fff;font-weight:600;cursor:pointer}
:focus-visible{outline:3px solid #ffb703;outline-offset:2px}p{color:#b3202a;margin:12px 0 0}</style>
<form method="post" action="/login"><h1>Agent team</h1><label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" required autofocus>
<button>Log in</button>[note]</form></html>"""


def password() -> str:
    return config.get("APP_PASSWORD")


def _sign(until: str) -> str:
    key = hashlib.sha256(b"agent-team-session:" + password().encode()).digest()  # a new password ends every old login
    return hmac.new(key, until.encode(), hashlib.sha256).hexdigest()


def _valid(cookie: str) -> bool:
    until, _, sign = cookie.partition(".")
    return until.isascii() and until.isdigit() and int(until) > time.time() and hmac.compare_digest(sign.encode(), _sign(until).encode())


class Gate:
    def __init__(self, app):
        self.app, self.wrong = app, []

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await (self.app(scope, receive, send) if scope["type"] == "lifespan" else PlainTextResponse("No", 403)(scope, receive, send))
        if scope["path"] == "/healthz":
            return await PlainTextResponse("ok")(scope, receive, send)
        if not password():
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        secure = headers.get("x-forwarded-proto", scope.get("scheme")) == "https"
        if scope["path"] == "/login" and scope["method"] == "POST":
            answer = await self.login(receive, secure)
        elif scope["path"] == "/logout" and scope["method"] == "POST":
            answer = RedirectResponse("/", 303)
            answer.delete_cookie(COOKIE)
        else:
            try:
                got = SimpleCookie(headers.get("cookie", "")).get(COOKIE)
            except Exception:
                got = None
            if got and _valid(got.value):
                return await self.app(scope, receive, send)
            answer = (HTMLResponse(PAGE.replace("[note]", ""), 401, {"Cache-Control": "no-store"}) if scope["method"] == "GET" and scope["path"] in ("/", "/login")
                      else JSONResponse({"detail": "Please log in again. Reload the page."}, 401))
        await answer(scope, receive, send)

    async def login(self, receive, secure: bool):
        now = time.time()
        self.wrong = [t for t in self.wrong if now - t < WINDOW]
        if len(self.wrong) >= TRIES:
            return HTMLResponse(PAGE.replace("[note]", '<p role="alert">Too many wrong tries. Wait 10 minutes.</p>'), 429)
        body, more = b"", True
        while more and len(body) < 5000:
            part = await receive()
            body, more = body + part.get("body", b""), part.get("more_body", False)
        typed = parse_qs(body.decode("utf-8", "replace")).get("password", [""])[0]
        if not hmac.compare_digest(typed.encode(), password().encode()):
            self.wrong.append(now)
            return HTMLResponse(PAGE.replace("[note]", '<p role="alert">That password is not right.</p>'), 401)
        until = str(int(now + DAYS * 86400))
        answer = RedirectResponse("/", 303)
        answer.set_cookie(COOKIE, f"{until}.{_sign(until)}", max_age=DAYS * 86400, httponly=True, secure=secure, samesite="lax")
        return answer
