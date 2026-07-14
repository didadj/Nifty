from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import socket
import threading
import time
import urllib.parse
import webbrowser
from collections import defaultdict, deque
from getpass import getpass
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from backend.app.services.market import Market, TF_SECONDS
from backend.app.services.analysis import analyse, ranking
from backend.app.services.risk import check
from backend.app.services.store import Store

BASE = Path(__file__).resolve().parent
FRONTEND = BASE / "frontend"
DATA = BASE / "data"
AUTH_FILE = DATA / "auth.json"
HOST = "0.0.0.0"
COOKIE_NAME = "nifty_session"
SESSION_TTL = 12 * 60 * 60
MAX_LOGIN_ATTEMPTS = 8
LOGIN_WINDOW = 15 * 60

DATA.mkdir(exist_ok=True)
market = Market()
store = Store(DATA / "nifty.db")

sessions: dict[str, float] = {}
login_attempts: dict[str, deque[float]] = defaultdict(deque)


def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def find_free_port(start=8000, end=8010):
    env_port = os.getenv("PORT")
    if env_port:
        return int(env_port)

    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                pass
    raise RuntimeError("Kein freier Port zwischen 8000 und 8010.")


def hash_password(password: str, salt: bytes | None = None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        250_000,
    )
    return {
        "salt": base64.b64encode(salt).decode("ascii"),
        "hash": base64.b64encode(digest).decode("ascii"),
    }


def configure_password():
    env_password = os.getenv("NIFTY_PASSWORD")
    if env_password:
        return {"mode": "env", **hash_password(env_password)}

    if AUTH_FILE.exists():
        return json.loads(AUTH_FILE.read_text(encoding="utf-8"))

    print()
    print("Beim ersten Start musst du ein privates NIFTY-Passwort festlegen.")
    while True:
        password = getpass("Neues Passwort: ")
        confirm = getpass("Passwort wiederholen: ")

        if password != confirm:
            print("Passwörter stimmen nicht überein.")
            continue
        if len(password) < 8:
            print("Das Passwort muss mindestens 8 Zeichen lang sein.")
            continue
        break

    auth = {"mode": "file", **hash_password(password)}
    AUTH_FILE.write_text(json.dumps(auth, indent=2), encoding="utf-8")
    print("Passwort wurde sicher gespeichert.")
    return auth


AUTH = configure_password()


def verify_password(password: str) -> bool:
    salt = base64.b64decode(AUTH["salt"])
    expected = base64.b64decode(AUTH["hash"])
    actual = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        250_000,
    )
    return hmac.compare_digest(actual, expected)


def market_worker():
    asyncio.run(market.loop(store))


def cleanup_sessions():
    now = time.time()
    expired = [token for token, until in sessions.items() if until <= now]
    for token in expired:
        sessions.pop(token, None)


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return 0
    return value


class Handler(BaseHTTPRequestHandler):
    server_version = "NIFTY/11.4"

    def log_message(self, format, *args):
        return

    def client_key(self):
        forwarded = self.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def parse_cookies(self):
        jar = cookies.SimpleCookie()
        jar.load(self.headers.get("Cookie", ""))
        return jar

    def authenticated(self):
        cleanup_sessions()
        jar = self.parse_cookies()
        morsel = jar.get(COOKIE_NAME)
        if not morsel:
            return False
        token = morsel.value
        expires = sessions.get(token, 0)
        if expires <= time.time():
            sessions.pop(token, None)
            return False
        sessions[token] = time.time() + SESSION_TTL
        return True

    def require_auth(self):
        if self.authenticated():
            return True
        self.send_response(302)
        self.send_header("Location", "/login")
        self.end_headers()
        return False

    def send_json(self, payload, status=200):
        data = json.dumps(json_safe(payload), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def error_json(self, message, status=400):
        self.send_json({"detail": str(message)}, status)

    def read_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length) if length else b""

    def read_json(self):
        raw = self.read_body()
        return json.loads(raw.decode("utf-8") or "{}")

    def send_login_page(self, error=""):
        error_html = (
            f'<div class="error">{error}</div>'
            if error
            else ""
        )
        page = f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>NIFTY Login</title>
<style>
:root{{--bg:#08050f;--panel:#150c22;--line:#5c2b7a;--text:#faf5ff;--muted:#ac9ab9;--purple:#9c39ff;--orange:#ff8126;}}
*{{box-sizing:border-box}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:
radial-gradient(circle at 25% 15%,#7c24c522,transparent 30%),
radial-gradient(circle at 80% 80%,#ff7a1820,transparent 28%),var(--bg);
font:15px system-ui;color:var(--text);padding:20px}}
.login{{width:min(420px,100%);background:linear-gradient(155deg,#1a0e2a,#0e0917);
border:1px solid var(--line);border-radius:18px;padding:30px;box-shadow:0 0 55px #8b35ff2b}}
.logo{{width:58px;height:58px;border-radius:17px;display:grid;place-items:center;font-size:31px;font-weight:1000;
background:linear-gradient(145deg,var(--orange),#c23fff 55%,#742cff);box-shadow:0 0 28px #b33cff55;margin-bottom:18px}}
h1{{margin:0;font-size:28px;letter-spacing:2px}}p{{color:var(--muted);line-height:1.5}}
label{{display:block;color:var(--muted);margin-top:22px}}
input{{display:block;width:100%;margin-top:8px;padding:14px;border-radius:9px;border:1px solid #55306f;
background:#10091b;color:white;outline:none;font-size:17px}}
input:focus{{border-color:#c54dff;box-shadow:0 0 0 4px #9d3aff1d}}
button{{width:100%;margin-top:18px;padding:14px;border:0;border-radius:9px;color:white;font-weight:900;font-size:16px;
background:linear-gradient(90deg,#8630ee,#c33fff 52%,var(--orange));cursor:pointer}}
.error{{background:#411522;color:#ff8da4;border:1px solid #8f304c;border-radius:8px;padding:10px;margin-top:16px}}
small{{display:block;color:#7f708b;margin-top:18px;text-align:center}}
</style>
</head>
<body>
<form class="login" method="post" action="/login">
<div class="logo">N</div>
<h1>NIFTY</h1>
<p>Privater Zugang zur AI Trading Research Demo.</p>
{error_html}
<label>Passwort
<input name="password" type="password" required autofocus autocomplete="current-password">
</label>
<button type="submit">Anmelden</button>
<small>Kein Benutzername · Keine Registrierung</small>
</form>
</body>
</html>"""
        data = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        params = urllib.parse.parse_qs(parsed.query)

        if path == "/login":
            if self.authenticated():
                self.send_response(302)
                self.send_header("Location", "/")
                self.end_headers()
            else:
                self.send_login_page()
            return

        if path == "/logout":
            jar = self.parse_cookies()
            morsel = jar.get(COOKIE_NAME)
            if morsel:
                sessions.pop(morsel.value, None)
            self.send_response(302)
            self.send_header("Set-Cookie", f"{COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax")
            self.send_header("Location", "/login")
            self.end_headers()
            return

        if not self.require_auth():
            return

        try:
            if path == "/api/health":
                return self.send_json({
                    "ok": True,
                    "version": "11.4",
                    "mode": "PASSWORD_PROTECTED_DEMO",
                })

            if path == "/api/instruments":
                query = params.get("q", [""])[0]
                asset = params.get("asset", ["all"])[0]
                rows = ranking(market, asset) if not query else market.search(query, asset)
                return self.send_json(rows)

            if path.startswith("/api/quote/"):
                symbol = path[len("/api/quote/"):]
                quote = market.quote(symbol)
                if not quote:
                    return self.error_json("Instrument nicht gefunden", 404)
                return self.send_json(quote)

            if path.startswith("/api/bars/"):
                symbol = path[len("/api/bars/"):]
                timeframe = params.get("timeframe", ["5m"])[0]
                limit = int(params.get("limit", ["220"])[0])
                if timeframe not in TF_SECONDS:
                    return self.error_json("Ungültiger Timeframe", 400)
                return self.send_json(market.aggregate(symbol, timeframe, limit))

            if path.startswith("/api/analysis/"):
                symbol = path[len("/api/analysis/"):]
                return self.send_json(analyse(symbol, market))

            if path == "/api/account":
                return self.send_json(store.account(market))

            if path == "/api/positions":
                return self.send_json(store.positions(market))

            if path == "/api/trades":
                return self.send_json(store.trades())

            return self.serve_static(path)

        except Exception as exc:
            return self.error_json(exc, 500)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path == "/login":
            key = self.client_key()
            now = time.time()
            attempts = login_attempts[key]
            while attempts and attempts[0] < now - LOGIN_WINDOW:
                attempts.popleft()

            if len(attempts) >= MAX_LOGIN_ATTEMPTS:
                self.send_login_page("Zu viele falsche Versuche. Bitte später erneut versuchen.")
                return

            form = urllib.parse.parse_qs(self.read_body().decode("utf-8"))
            password = form.get("password", [""])[0]

            if not verify_password(password):
                attempts.append(now)
                self.send_login_page("Passwort ist falsch.")
                return

            attempts.clear()
            token = secrets.token_urlsafe(32)
            sessions[token] = now + SESSION_TTL

            secure = self.headers.get("X-Forwarded-Proto", "").lower() == "https"
            cookie = (
                f"{COOKIE_NAME}={token}; Path=/; Max-Age={SESSION_TTL}; "
                f"HttpOnly; SameSite=Lax"
            )
            if secure:
                cookie += "; Secure"

            self.send_response(302)
            self.send_header("Set-Cookie", cookie)
            self.send_header("Location", "/")
            self.end_headers()
            return

        if not self.authenticated():
            return self.error_json("Nicht angemeldet", 401)

        try:
            body = self.read_json()

            if path == "/api/account/set":
                amount = float(body.get("amount", 0))
                if amount <= 0:
                    return self.error_json("Ungültiger Betrag")
                store.set_balance(amount)
                return self.send_json({"ok": True})

            if path == "/api/account/deposit":
                amount = float(body.get("amount", 0))
                if amount <= 0:
                    return self.error_json("Ungültiger Betrag")
                store.deposit(amount)
                return self.send_json({"ok": True})

            if path == "/api/risk":
                symbol = str(body.get("symbol", ""))
                action = str(body.get("action", "long"))
                quantity = float(body.get("quantity", 0))
                leverage = int(body.get("leverage", 1))
                stop_loss = body.get("stop_loss")
                stop_loss = float(stop_loss) if stop_loss not in (None, "") else None
                return self.send_json(
                    check(
                        store.account(market),
                        market.quote(symbol),
                        action,
                        quantity,
                        leverage,
                        stop_loss,
                    )
                )

            if path == "/api/orders":
                request = SimpleNamespace(
                    symbol=str(body.get("symbol", "")),
                    action=str(body.get("action", "")),
                    quantity=float(body.get("quantity", 0)),
                    leverage=int(body.get("leverage", 1)),
                    stop_loss=(
                        float(body["stop_loss"])
                        if body.get("stop_loss") not in (None, "")
                        else None
                    ),
                    take_profit=(
                        float(body["take_profit"])
                        if body.get("take_profit") not in (None, "")
                        else None
                    ),
                    trailing_pct=(
                        float(body["trailing_pct"])
                        if body.get("trailing_pct") not in (None, "")
                        else None
                    ),
                )

                if request.action != "close":
                    risk = check(
                        store.account(market),
                        market.quote(request.symbol),
                        request.action,
                        request.quantity,
                        request.leverage,
                        request.stop_loss,
                    )
                    if not risk["allowed"]:
                        return self.error_json(" | ".join(risk["reasons"]), 400)

                return self.send_json(store.execute(request, market))

            return self.error_json("Nicht gefunden", 404)

        except ValueError as exc:
            return self.error_json(exc, 400)
        except Exception as exc:
            return self.error_json(exc, 500)

    def serve_static(self, path):
        relative = path.lstrip("/") or "index.html"
        target = (FRONTEND / relative).resolve()

        try:
            target.relative_to(FRONTEND.resolve())
        except ValueError:
            return self.error_json("Ungültiger Pfad", 403)

        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            target = FRONTEND / "index.html"

        data = target.read_bytes()
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"

        self.send_response(200)
        self.send_header(
            "Content-Type",
            f"{mime}; charset=utf-8"
            if mime.startswith("text/") or mime == "application/javascript"
            else mime,
        )
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def open_browser(port):
    time.sleep(1.5)
    webbrowser.open(f"http://127.0.0.1:{port}")


def main():
    port = find_free_port()
    local_ip = get_local_ip()

    threading.Thread(target=market_worker, daemon=True).start()
    if not os.getenv("PORT"):
        threading.Thread(target=open_browser, args=(port,), daemon=True).start()

    print("=" * 64)
    print("NIFTY V11.4 PASSWORD PROTECTED")
    print(f"Laptop: http://127.0.0.1:{port}")
    print(f"Handy im gleichen WLAN: http://{local_ip}:{port}")
    print("Vor der App erscheint ausschließlich ein Passwortfeld.")
    print("Dieses Fenster offen lassen, solange NIFTY läuft.")
    print("=" * 64)

    ThreadingHTTPServer((HOST, port), Handler).serve_forever()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"\nSTARTFEHLER: {exc}")
        input("Enter zum Schließen...")
        raise
