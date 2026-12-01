import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from services import create_server, request_json
from telemetry import Metrics, context, p95, find_trace


class MetricsTests(unittest.TestCase):
    def test_empty_window_is_no_data(self):
        result = Metrics().snapshot()
        self.assertEqual(result["alert"], "NO_DATA")
        self.assertIsNone(result["success_pct"])
        self.assertIsNone(result["p95_ms"])

    def test_minimum_sample_requirement(self):
        m = Metrics()
        for _ in range(19):
            m.record(200, 10, "training")
        self.assertEqual(m.snapshot()["alert"], "NO_DATA")
        m.record(200, 10, "training")
        self.assertEqual(m.snapshot()["alert"], "OK")

    def test_five_percent_boundary_and_recovery_window(self):
        m = Metrics()
        for _ in range(19):
            m.record(200, 10, "training")
        m.record(503, 10, "training")
        self.assertEqual(m.snapshot()["error_pct"], 5)
        self.assertEqual(m.snapshot()["alert"], "OK")
        m.record(503, 10, "training")
        self.assertEqual(m.snapshot()["alert"], "FIRING")
        for _ in range(20):
            m.record(200, 10, "training")
        self.assertEqual(m.snapshot()["alert"], "OK")
        self.assertEqual(m.snapshot()["errors_total"], 2)

    def test_nearest_rank_and_latency_boundary(self):
        self.assertEqual(p95([10] * 19 + [400]), 10)
        self.assertEqual(p95([10] * 18 + [400] * 2), 400)
        m = Metrics()
        for _ in range(20):
            m.record(200, 250, "training")
        self.assertEqual(m.snapshot()["alert"], "OK")
        for _ in range(2):
            m.record(200, 300, "training")
        self.assertEqual(m.snapshot()["alert"], "FIRING")

    def test_stale_traffic_cannot_remain_ok(self):
        m = Metrics()
        for _ in range(20):
            m.record(200, 10, "training")
        self.assertEqual(m.snapshot(now=time.time() + 61)["alert"], "NO_DATA")

    def test_invalid_inputs_do_not_enter_valid_denominator(self):
        m = Metrics()
        m.record_invalid()
        self.assertEqual(m.snapshot()["valid_total"], 0)
        self.assertEqual(m.snapshot()["invalid_total"], 1)


class ContextTests(unittest.TestCase):
    def test_valid_context_is_preserved(self):
        self.assertEqual(context("00-" + "a" * 32 + "-" + "b" * 16 + "-01"), ("a" * 32, "b" * 16))

    def test_invalid_and_zero_context_restart_trace(self):
        for header in ["bad", "00-" + "0" * 32 + "-" + "b" * 16 + "-01"]:
            trace, parent = context(header)
            self.assertEqual(len(trace), 32)
            self.assertIsNone(parent)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.key = "training-key-no-external-use-1234"
        self.fee = create_server("fee", 0, self.temp.name, self.key)
        self.fee_url = "http://127.0.0.1:" + str(self.fee.server_port)
        self.api = create_server("api", 0, self.temp.name, self.key, self.fee_url)
        self.api_url = "http://127.0.0.1:" + str(self.api.server_port)
        self.threads = []
        for server in [self.api, self.fee]:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.threads.append(thread)

    def tearDown(self):
        for server in [self.api, self.fee]:
            server.shutdown()
            server.server_close()
        for thread in self.threads:
            thread.join(timeout=3)
        self.temp.cleanup()

    def mode(self, value):
        return request_json(self.fee_url + "/admin/mode", {"X-API-Key": self.key}, {"mode": value})

    def test_trace_has_four_spans_and_cross_service_parent_links(self):
        status, body = request_json(self.api_url + "/biaya?amount=50000")
        self.assertEqual(status, 200)
        self.assertEqual(body["biaya"], 500)
        spans = find_trace(self.temp.name, body["trace_id"])
        self.assertEqual(len(spans), 4)
        by_name = {x["name"]: x for x in spans}
        self.assertEqual(by_name["api.call_fee"]["parent_span_id"], by_name["api.request"]["span_id"])
        self.assertEqual(by_name["fee.request"]["parent_span_id"], by_name["api.call_fee"]["span_id"])
        self.assertEqual(by_name["fee.lookup_simulated"]["parent_span_id"], by_name["fee.request"]["span_id"])

    def test_business_failure_with_health_200_and_alert(self):
        self.mode("error")
        for _ in range(20):
            self.assertEqual(request_json(self.api_url + "/biaya?amount=50000")[0], 503)
        self.assertEqual(request_json(self.api_url + "/health")[0], 200)
        _, metrics = request_json(self.api_url + "/metrics.json")
        self.assertEqual(metrics["alert"], "FIRING")
        self.assertEqual(metrics["success_pct"], 0)

    def test_slow_span_records_injected_delay(self):
        self.mode("slow")
        _, body = request_json(self.api_url + "/biaya?amount=50000")
        spans = find_trace(self.temp.name, body["trace_id"])
        work = next(x for x in spans if x["name"] == "fee.lookup_simulated")
        self.assertGreaterEqual(work["duration_ms"], 300)

    def test_invalid_and_unauthorized_requests(self):
        self.assertEqual(request_json(self.fee_url + "/admin/mode", body={"mode": "error"})[0], 401)
        self.assertEqual(request_json(self.api_url + "/biaya?amount=-1")[0], 400)
        _, metrics = request_json(self.api_url + "/metrics.json")
        self.assertEqual(metrics["valid_total"], 0)
        self.assertEqual(metrics["invalid_total"], 1)

    def test_query_and_key_not_logged_and_dashboard_available(self):
        request_json(self.api_url + "/biaya?amount=50000&token=PRIVATE_QUERY_SENTINEL", {"X-API-Key": self.key})
        files = list(Path(self.temp.name).glob("*.jsonl"))
        raw = "".join(p.read_text() for p in files)
        self.assertNotIn(self.key, raw)
        self.assertNotIn("PRIVATE_QUERY_SENTINEL", raw)
        self.assertNotIn("amount=", raw)
        from urllib.request import urlopen
        with urlopen(self.api_url + "/dashboard") as response:
            self.assertEqual(response.status, 200)
            self.assertIn("Observability Lab", response.read().decode())


if __name__ == "__main__":
    unittest.main()
