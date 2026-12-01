"""Layanan HTTP latihan SDI. Pustaka standar, tanpa database atau secret nyata."""
import json
import hmac
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


def biaya(amount):
    if type(amount) is not int or amount < 0:
        raise ValueError("amount harus integer nonnegatif")
    return 0 if amount < 50_000 else min(amount // 100, 5_000)


def read_api_key(filename):
    if not filename:
        return None
    value = Path(filename).read_text(encoding="utf-8").strip()
    if len(value) < 20 or not value.isascii():
        raise ValueError("file API key latihan tidak valid")
    return value


def make_handler(version, environment, mode, api_key=None):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, body):
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/health":
                # Sengaja dangkal: respons proses, bukan kesiapan transaksi.
                return self.send_json(200, {"status": "up", "version": version})
            if url.path == "/version":
                return self.send_json(200, {"version": version, "environment": environment})
            if url.path == "/admin/check":
                if not api_key:
                    return self.send_json(503, {"error": "key not configured"})
                supplied = self.headers.get("X-API-Key", "")
                if not hmac.compare_digest(supplied.encode("utf-8"), api_key.encode("utf-8")):
                    return self.send_json(401, {"error": "unauthorized"})
                return self.send_json(200, {"authorized": True})
            if url.path != "/biaya":
                return self.send_json(404, {"error": "not found"})
            if mode != "normal":
                return self.send_json(503, {"error": "maintenance"})
            values = parse_qs(url.query).get("amount", [])
            try:
                if len(values) != 1:
                    raise ValueError("satu amount diperlukan")
                amount = int(values[0])
                fee = biaya(amount)
            except (ValueError, TypeError):
                return self.send_json(400, {"error": "amount harus integer nonnegatif"})
            return self.send_json(200, {"amount": amount, "biaya": fee})

    return Handler


if __name__ == "__main__":
    server = ThreadingHTTPServer(
        ("0.0.0.0", int(os.getenv("PORT", "8000"))),
        make_handler(os.getenv("APP_VERSION", "dev"),
                     os.getenv("APP_ENV", "local"), os.getenv("SERVICE_MODE", "normal"),
                     read_api_key(os.getenv("API_KEY_FILE"))),
    )
    print("Layanan aktif pada port", server.server_port, flush=True)
    server.serve_forever()
