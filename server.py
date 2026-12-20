from __future__ import annotations

import json
import mimetypes
import os
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from calendar_service import CalendarService

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
CONFIG_PATH = BASE_DIR / "config.json"


def _make_handler(service: CalendarService) -> type[BaseHTTPRequestHandler]:
    class CalendarRequestHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: HTTPStatus, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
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
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            route = parsed.path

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
                params = parse_qs(parsed.query)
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
            # Keep logs concise and avoid printing noisy polling details.
            if args and str(args[0]).startswith("GET /api/health"):
                return
            super().log_message(format, *args)

    return CalendarRequestHandler


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    service = CalendarService(CONFIG_PATH)
    server = ThreadingHTTPServer((host, port), _make_handler(service))
    cfg = service.get_config()
    mode = "DEMO MODE (add config.json for live Google Calendar)" if cfg.demo_mode else f"{len(cfg.calendars)} calendar(s) configured"
    print(f"{cfg.title} running at http://{host}:{port} — {mode}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
