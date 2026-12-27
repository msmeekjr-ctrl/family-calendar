from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import threading
import time
from datetime import date
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from calendar_service import CalendarService

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CONFIG_PATH = BASE_DIR / "config.json"

# When ACCESS_KEY is set (required for any public/online hosting), every
# route except /api/health needs the key. Clients can present it as an
# X-Access-Key header, a ?key=... query parameter (the TV app and the
# login form use this; the server then sets a cookie and redirects to a
# clean URL), or the cookie set by an earlier successful login.
# When ACCESS_KEY is empty the server is open, which is only appropriate
# on a trusted home network.
ACCESS_KEY = os.getenv("ACCESS_KEY", "").strip()
COOKIE_NAME = "calendar_access"
COOKIE_MAX_AGE = 60 * 60 * 24 * 365  # 1 year, so the TV stays signed in

# Basic brute-force brake: too many wrong keys from one address in the
# window and further attempts get a 429 for a while.
MAX_FAILED_ATTEMPTS = 20
FAILED_WINDOW_SECONDS = 600
_failed_attempts: dict[str, list[float]] = {}
_failed_lock = threading.Lock()


def _cookie_token() -> str:
    """Value stored in the cookie: derived from the key, never the key itself."""
    return hmac.new(
        ACCESS_KEY.encode("utf-8"), b"family-calendar-cookie-v1", hashlib.sha256
    ).hexdigest()


def _key_matches(candidate: str | None) -> bool:
    if not ACCESS_KEY or not candidate:
        return False
    return hmac.compare_digest(candidate, ACCESS_KEY)


_LOGIN_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Family Calendar</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0;
         display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }}
  form {{ background: #1e293b; padding: 2rem; border-radius: 1rem; width: min(90vw, 22rem); }}
  h1 {{ font-size: 1.4rem; margin: 0 0 1rem; }}
  p.error {{ color: #f87171; }}
  input {{ width: 100%; box-sizing: border-box; padding: 0.75rem; font-size: 1rem;
           border-radius: 0.5rem; border: 1px solid #475569; background: #0f172a; color: #e2e8f0; }}
  button {{ width: 100%; margin-top: 1rem; padding: 0.75rem; font-size: 1rem; border: 0;
            border-radius: 0.5rem; background: #2563eb; color: white; cursor: pointer; }}
</style>
</head>
<body>
<form method="get" action="/">
  <h1>Family Calendar</h1>
  {error}
  <label for="key">Access key</label>
  <input id="key" name="key" type="password" autocomplete="current-password" autofocus />
  <button type="submit">Open calendar</button>
</form>
</body>
</html>
"""


def _make_handler(service: CalendarService) -> type[BaseHTTPRequestHandler]:
    class CalendarRequestHandler(BaseHTTPRequestHandler):
        # -- response helpers -------------------------------------------------

        def _security_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            # The access key can arrive in the URL; never leak it via Referer.
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")

        def _send_json(self, status: HTTPStatus, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, rel_path: str) -> None:
            cleaned = rel_path.lstrip("/") or "index.html"
            target = (STATIC_DIR / cleaned).resolve()
            if not target.is_relative_to(STATIC_DIR) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            content_type, _ = mimetypes.guess_type(target.name)
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{content_type or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(data)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(data)

        # -- access-key gate ----------------------------------------------------

        def _client_ip(self) -> str:
            forwarded = self.headers.get("X-Forwarded-For", "")
            if forwarded:
                return forwarded.split(",")[0].strip()
            return self.client_address[0]

        def _too_many_failures(self) -> bool:
            now = time.monotonic()
            with _failed_lock:
                attempts = [
                    t for t in _failed_attempts.get(self._client_ip(), [])
                    if now - t < FAILED_WINDOW_SECONDS
                ]
                _failed_attempts[self._client_ip()] = attempts
                return len(attempts) >= MAX_FAILED_ATTEMPTS

        def _record_failure(self) -> None:
            with _failed_lock:
                _failed_attempts.setdefault(self._client_ip(), []).append(time.monotonic())

        def _cookie_header(self) -> str:
            secure = (
                self.headers.get("X-Forwarded-Proto", "").lower() == "https"
            )
            parts = [
                f"{COOKIE_NAME}={_cookie_token()}",
                "Path=/",
                f"Max-Age={COOKIE_MAX_AGE}",
                "HttpOnly",
                "SameSite=Lax",
            ]
            if secure:
                parts.append("Secure")
            return "; ".join(parts)

        def _authorized_via_cookie(self) -> bool:
            raw = self.headers.get("Cookie", "")
            if not raw:
                return False
            try:
                jar = SimpleCookie(raw)
            except Exception:
                return False
            morsel = jar.get(COOKIE_NAME)
            return bool(morsel) and hmac.compare_digest(morsel.value, _cookie_token())

        def _check_access(self, route: str, params: dict) -> bool:
            """Return True if the request may proceed (response already sent if not)."""
            if not ACCESS_KEY or route == "/api/health":
                return True

            if self._authorized_via_cookie():
                return True
            if _key_matches(self.headers.get("X-Access-Key")):
                return True

            query_key = params.get("key", [None])[0]
            if query_key is not None:
                if self._too_many_failures():
                    self._send_json(
                        HTTPStatus.TOO_MANY_REQUESTS,
                        {"error": "Too many attempts; try again later"},
                    )
                    return False
                if _key_matches(query_key):
                    if route.startswith("/api/"):
                        return True
                    # Set the cookie and bounce to the same URL without the
                    # key in it, so it doesn't linger in history/logs.
                    clean_params = {
                        k: v for k, v in params.items() if k != "key"
                    }
                    location = route
                    if clean_params:
                        location += "?" + urlencode(clean_params, doseq=True)
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", location)
                    self.send_header("Set-Cookie", self._cookie_header())
                    self.send_header("Cache-Control", "no-store")
                    self._security_headers()
                    self.end_headers()
                    return False
                self._record_failure()

            if route.startswith("/api/"):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "Access key required"})
                return False

            error = (
                '<p class="error">That access key was not correct.</p>'
                if query_key is not None
                else ""
            )
            body = _LOGIN_PAGE.format(error=error).encode("utf-8")
            self.send_response(HTTPStatus.UNAUTHORIZED)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)
            return False

        # -- routes -------------------------------------------------------------

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = parsed.path
            params = parse_qs(parsed.query)

            if not self._check_access(route, params):
                return

            if route == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True})
                return

            if route == "/api/config":
                try:
                    cfg = service.get_config()
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Invalid configuration"})
                    return
                self._send_json(HTTPStatus.OK, cfg.public_dict())
                return

            if route == "/api/events":
                start_raw = params.get("start", [None])[0]
                start_date: date | None = None
                if start_raw:
                    try:
                        start_date = date.fromisoformat(start_raw)
                    except ValueError:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid start date; use YYYY-MM-DD"})
                        return
                try:
                    payload = service.get_week_events(start=start_date)
                except Exception:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Failed to load calendar events"})
                    return
                self._send_json(HTTPStatus.OK, payload)
                return

            self._send_static(route)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            # Keep logs concise, skip polling noise, and never log the key.
            if args and str(args[0]).startswith("GET /api/health"):
                return
            redacted = tuple(
                re.sub(r"([?&]key=)[^&\s\"]+", r"\1REDACTED", str(arg)) for arg in args
            )
            super().log_message(format, *redacted)

    return CalendarRequestHandler


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    service = CalendarService(CONFIG_PATH)
    server = ThreadingHTTPServer((host, port), _make_handler(service))
    cfg = service.get_config()
    mode = "DEMO MODE (add config.json for live Google Calendar)" if cfg.demo_mode else f"{len(cfg.calendars)} calendar(s) configured"
    auth = "access key required" if ACCESS_KEY else "NO ACCESS KEY SET (trusted network only)"
    print(f"{cfg.title} running at http://{host}:{port} — {mode}; {auth}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
