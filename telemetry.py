"""Instrumentasi manual untuk lab, bukan implementasi lengkap SDK OpenTelemetry."""
from collections import deque
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import secrets
import threading
import time


def context(header=None):
    match = re.fullmatch(r"00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})", header or "")
    if match and int(match[1], 16) and int(match[2], 16):
        return match[1], match[2]
    return secrets.token_hex(16), None


def traceparent(trace_id, span_id):
    return "00-" + trace_id + "-" + span_id + "-01"


def p95(values):
    if not values:
        return None
    values = sorted(values)
    return values[math.ceil(0.95 * len(values)) - 1]


class Telemetry:
    def __init__(self, service, directory):
        self.service = service
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()

    def write(self, kind, data):
        record = {"timestamp": datetime.now(timezone.utc).isoformat(), "service": self.service, **data}
        with self.lock, (self.directory / (self.service + "_" + kind + ".jsonl")).open("a") as stream:
            stream.write(json.dumps(record) + "\n")

    def log(self, route, status, duration_ms, trace_id, span_id):
        # Allowlist. Tidak menyimpan query, header, amount, key, atau payload request.
        self.write("logs", {"level": "ERROR" if status >= 500 else "INFO", "route": route,
                   "status": status, "duration_ms": round(duration_ms, 3),
                   "trace_id": trace_id, "span_id": span_id})


class Span:
    def __init__(self, telemetry, name, trace_id, parent=None, kind="internal"):
        self.telemetry, self.name, self.trace_id = telemetry, name, trace_id
        self.parent, self.kind, self.span_id = parent, kind, secrets.token_hex(8)
        self.status = "OK"

    def __enter__(self):
        self.start_unix_ns, self.start_perf = time.time_ns(), time.perf_counter()
        return self

    def __exit__(self, typ, value, traceback):
        self.duration_ms = (time.perf_counter() - self.start_perf) * 1000
        if typ:
            self.status = "ERROR"
        self.telemetry.write("spans", {"trace_id": self.trace_id, "span_id": self.span_id,
             "parent_span_id": self.parent, "name": self.name, "kind": self.kind,
             "start_unix_ns": self.start_unix_ns, "duration_ms": round(self.duration_ms, 3),
             "status": self.status})


class Metrics:
    def __init__(self, window=20, min_samples=20, stale_seconds=60,
                 error_threshold=0.05, latency_threshold_ms=250):
        if not (0 < min_samples <= window and stale_seconds > 0 and 0 <= error_threshold <= 1 and latency_threshold_ms > 0):
            raise ValueError("aturan alert tidak valid")
        self.lock = threading.Lock()
        self.events = deque(maxlen=window)
        self.window, self.min_samples, self.stale_seconds = window, min_samples, stale_seconds
        self.error_threshold, self.latency_threshold_ms = error_threshold, latency_threshold_ms
        self.total, self.errors, self.invalid = 0, 0, 0

    def record(self, status, duration_ms, trace_id):
        with self.lock:
            self.total += 1
            self.errors += int(status >= 500)
            self.events.append({"status": status, "duration_ms": duration_ms, "trace_id": trace_id,
                                "ended_at": time.time()})

    def record_invalid(self):
        with self.lock:
            self.invalid += 1

    def snapshot(self, now=None):
        now = time.time() if now is None else now
        with self.lock:
            events = list(self.events)
            total, errors, invalid = self.total, self.errors, self.invalid
        n = len(events)
        rate = sum(x["status"] >= 500 for x in events) / n if n else None
        latency = p95([x["duration_ms"] for x in events])
        stale = not events or now - events[-1]["ended_at"] > self.stale_seconds
        reasons = []
        if n < self.min_samples or stale:
            state = "NO_DATA"
            reasons.append("insufficient samples" if n < self.min_samples else "no fresh traffic")
        else:
            if rate > self.error_threshold:
                reasons.append("error rate above threshold")
            if latency > self.latency_threshold_ms:
                reasons.append("p95 above threshold")
            state = "FIRING" if reasons else "OK"
        return {"valid_total": total, "errors_total": errors, "invalid_total": invalid,
                "window_type": "last valid completed requests", "window_size": self.window,
                "window_n": n, "success_pct": round(100 * (1 - rate), 3) if rate is not None else None,
                "error_pct": round(100 * rate, 3) if rate is not None else None,
                "p95_ms": round(latency, 3) if latency is not None else None,
                "min_samples": self.min_samples, "stale_after_seconds": self.stale_seconds,
                "error_threshold_pct": 100 * self.error_threshold, "latency_threshold_ms": self.latency_threshold_ms,
                "alert": state, "reasons": reasons,
                "latest_trace_id": events[-1]["trace_id"] if events else None}


def find_trace(directory, trace_id):
    if not re.fullmatch("[0-9a-f]{32}", trace_id):
        raise ValueError("trace ID harus 32 karakter hex")
    rows = []
    for name in ["api_spans.jsonl", "fee_spans.jsonl"]:
        path = Path(directory) / name
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if row.get("trace_id") == trace_id:
                    rows.append(row)
    return sorted(rows, key=lambda x: x["start_unix_ns"])
