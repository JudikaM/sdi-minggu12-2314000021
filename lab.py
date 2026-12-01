import argparse
import json
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
from services import request_json
from telemetry import find_trace

ROOT = Path(__file__).resolve().parent
STATE, EVIDENCE = ROOT / ".runtime", ROOT / "evidence"
KEY = ROOT / ".secrets" / "api_key.txt"


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n")


def prepare():
    STATE.mkdir(exist_ok=True)
    EVIDENCE.mkdir(exist_ok=True)
    KEY.parent.mkdir(exist_ok=True)
    KEY.parent.chmod(0o700)
    if not KEY.exists():
        KEY.write_text(secrets.token_urlsafe(32) + "\n")
        KEY.chmod(0o600)


def urls():
    return json.loads((STATE / "endpoints.json").read_text())


def serve(api_port, fee_port):
    prepare()
    if not (0 < api_port < 65536 and 0 < fee_port < 65536):
        raise ValueError("port harus antara 1 dan 65535")
    if api_port == fee_port:
        raise ValueError("port API dan fee harus berbeda")
    for port in [api_port, fee_port]:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    points = {"api": "http://127.0.0.1:" + str(api_port), "fee": "http://127.0.0.1:" + str(fee_port)}
    save(STATE / "endpoints.json", points)
    children = []
    def stop(*_):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, stop)
    try:
        for role, port in [("fee", fee_port), ("api", api_port)]:
            console = (STATE / (role + "-console.log")).open("a")
            command = [sys.executable, str(ROOT / "services.py"), role, "--port", str(port),
                       "--directory", str(STATE), "--key-file", str(KEY), "--fee-url", points["fee"]]
            children.append(subprocess.Popen(command, cwd=ROOT, stdout=console, stderr=console))
            console.close()
        deadline = time.monotonic() + 10
        while True:
            if any(child.poll() is not None for child in children):
                raise RuntimeError("service gagal startup; periksa .runtime/*-console.log")
            try:
                for role in ["api", "fee"]:
                    status, body = request_json(points[role] + "/health")
                    if status != 200 or body.get("service") != role:
                        raise ValueError("service identity mismatch")
                break
            except (OSError, ValueError):
                if time.monotonic() > deadline:
                    raise RuntimeError("startup timeout")
                time.sleep(0.1)
        print("READY. Dashboard: " + points["api"] + "/dashboard", flush=True)
        print("Biarkan terminal ini aktif. Gunakan terminal kedua. Ctrl+C untuk berhenti.", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError("salah satu service berhenti")
    except KeyboardInterrupt:
        print("Menghentikan dua service latihan…", flush=True)
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)


def load(label, mode, count):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", label):
        raise ValueError("label hanya huruf, angka, underscore atau dash")
    if not 1 <= count <= 200:
        raise ValueError("jumlah request harus 1–200")
    destination = EVIDENCE / (label + ".json")
    if destination.exists():
        raise ValueError("label bukti sudah ada; gunakan label baru")
    endpoints = urls()
    status, _ = request_json(endpoints["fee"] + "/admin/mode", {"X-API-Key": KEY.read_text().strip()}, {"mode": mode})
    if status != 200:
        raise RuntimeError("perubahan mode ditolak")
    samples = []
    for _ in range(count):
        start = time.perf_counter()
        status, body = request_json(endpoints["api"] + "/biaya?amount=50000")
        samples.append({"status": status, "trace_id": body.get("trace_id"),
                        "client_ms": round(1000 * (time.perf_counter() - start), 3)})
    _, metrics = request_json(endpoints["api"] + "/metrics.json")
    _, health = request_json(endpoints["api"] + "/health")
    value = {"label": label, "mode": mode, "requests_sent": count, "api_health": health,
             "metrics": metrics, "samples": samples}
    save(destination, value)
    print(json.dumps({"label": label, "mode": mode, "metrics": metrics, "evidence": str(destination)}, indent=2))


def trace(phase=None, trace_id=None):
    if phase:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", phase):
            raise ValueError("phase tidak valid")
        data = json.loads((EVIDENCE / (phase + ".json")).read_text())
        trace_id = data["samples"][0]["trace_id"]
    spans = find_trace(STATE, trace_id)
    if not spans:
        raise ValueError("trace belum ditemukan")
    result = {"trace_id": trace_id, "spans": spans}
    if phase:
        save(EVIDENCE / ("trace-" + phase + ".json"), result)
    print(json.dumps(result, indent=2))


def main():
    p = argparse.ArgumentParser(description="SDI 12 — lab observability lokal")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--api-port", type=int, default=8084)
    s.add_argument("--fee-port", type=int, default=8085)
    l = sub.add_parser("load")
    l.add_argument("label")
    l.add_argument("--mode", choices=["normal", "slow", "error"], default="normal")
    l.add_argument("--count", type=int, default=30)
    t = sub.add_parser("trace")
    group = t.add_mutually_exclusive_group(required=True)
    group.add_argument("--phase")
    group.add_argument("--id")
    sub.add_parser("snapshot")
    args = p.parse_args()
    if args.command == "serve":
        serve(args.api_port, args.fee_port)
    elif args.command == "load":
        load(args.label, args.mode, args.count)
    elif args.command == "trace":
        trace(args.phase, args.id)
    else:
        print(json.dumps(request_json(urls()["api"] + "/metrics.json")[1], indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print("ERROR:", error, file=sys.stderr)
        raise SystemExit(1)
