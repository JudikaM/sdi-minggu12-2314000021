import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
from business import biaya, read_api_key
from telemetry import Telemetry, Span, Metrics, context, traceparent, find_trace


def request_json(url, headers=None, body=None):
    req = Request(url, headers=headers or {}, data=json.dumps(body).encode() if body is not None else None)
    try:
        response = urlopen(req, timeout=3)
    except HTTPError as error:
        response = error
    with response:
        return response.code, json.load(response)


class LabServer(ThreadingHTTPServer):
    daemon_threads = True


def create_server(role, port, directory, key, fee_url="http://127.0.0.1:8085"):
    telemetry = Telemetry(role, directory)
    metrics = Metrics(**json.loads((Path(__file__).parent / "alert_rules.json").read_text()))
    mode = {"value": "normal"}
    mode_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Hindari log request mentah/query/header.

        def reply(self, status, body, trace_id=None, content_type="application/json"):
            raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            if trace_id:
                self.send_header("X-Trace-ID", trace_id)
            self.end_headers()
            self.wfile.write(raw)

        def authorized(self):
            return hmac.compare_digest(self.headers.get("X-API-Key", "").encode(), key.encode())

        def do_POST(self):
            if role != "fee" or urlsplit(self.path).path != "/admin/mode":
                return self.reply(404, {"error": "not found"})
            if not self.authorized():
                return self.reply(401, {"error": "unauthorized"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 1024:
                    raise ValueError("bad length")
                data = json.loads(self.rfile.read(length))
                value = data["mode"]
                if value not in {"normal", "slow", "error"}:
                    raise ValueError("bad mode")
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {"error": "invalid mode"})
            with mode_lock:
                mode["value"] = value
            telemetry.write("logs", {"level": "INFO", "event": "mode_changed", "mode": value})
            return self.reply(200, {"mode": value})

        def do_GET(self):
            parsed = urlsplit(self.path)
            route = parsed.path
            if route == "/health":
                return self.reply(200, {"status": "up", "service": role})
            if route == "/version":
                return self.reply(200, {"version": "1.2.0", "service": role, "environment": "observability-lab"})
            if route == "/admin/check":
                return self.reply(200 if self.authorized() else 401, {"authorized": self.authorized()})
            if role == "api" and route == "/metrics.json":
                return self.reply(200, metrics.snapshot())
            if role == "api" and route == "/dashboard":
                return self.reply(200, (Path(__file__).parent / "dashboard.html").read_text(), content_type="text/html; charset=utf-8")
            if role == "api" and route == "/trace":
                try:
                    trace_id = parse_qs(parsed.query).get("id", [""])[0]
                    spans = find_trace(directory, trace_id)
                except ValueError:
                    return self.reply(400, {"error": "invalid trace id"})
                return self.reply(200, {"trace_id": trace_id, "spans": spans})
            if route != ("/biaya" if role == "api" else "/quote"):
                return self.reply(404, {"error": "not found"})
            if role == "fee" and not self.authorized():
                return self.reply(401, {"error": "unauthorized"})
            trace_id, parent = context(self.headers.get("traceparent"))
            try:
                amounts = parse_qs(parsed.query).get("amount", [])
                if len(amounts) != 1:
                    raise ValueError("one amount required")
                amount = int(amounts[0])
                if amount < 0:
                    raise ValueError("invalid amount")
            except ValueError:
                metrics.record_invalid()
                telemetry.log(route, 400, 0, trace_id, "")
                return self.reply(400, {"error": "invalid amount", "trace_id": trace_id}, trace_id)
            with Span(telemetry, role + ".request", trace_id, parent, "server") as root:
                if role == "fee":
                    with mode_lock:
                        current = mode["value"]
                    with Span(telemetry, "fee.lookup_simulated", trace_id, root.span_id) as work:
                        if current == "slow":
                            time.sleep(0.35)
                        if current == "error":
                            status, body = 503, {"error": "simulated dependency failure"}
                            work.status = "ERROR"
                        else:
                            status, body = 200, {"amount": amount, "biaya": biaya(amount)}
                else:
                    with Span(telemetry, "api.call_fee", trace_id, root.span_id, "client") as client:
                        try:
                            status, body = request_json(fee_url + "/quote?amount=" + str(amount),
                                  {"X-API-Key": key, "traceparent": traceparent(trace_id, client.span_id)})
                        except (URLError, OSError, ValueError):
                            status, body = 503, {"error": "fee unavailable"}
                        if status != 200:
                            status, body = 503, {"error": "fee unavailable"}
                            client.status = "ERROR"
                if status >= 500:
                    root.status = "ERROR"
            metrics.record(status, root.duration_ms, trace_id)
            telemetry.log(route, status, root.duration_ms, trace_id, root.span_id)
            self.reply(status, {**body, "trace_id": trace_id}, trace_id)

    server = LabServer(("127.0.0.1", port), Handler)
    server.metrics = metrics
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["api", "fee"])
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--fee-url", default="http://127.0.0.1:8085")
    args = parser.parse_args()
    server = create_server(args.role, args.port, args.directory, read_api_key(args.key_file), args.fee_url)
    print(args.role + " ready on 127.0.0.1:" + str(server.server_port), flush=True)
    server.serve_forever()
