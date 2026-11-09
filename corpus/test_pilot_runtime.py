import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from psycopg import OperationalError

from corpus.api import app


class PilotHealthTest(unittest.TestCase):
    def test_liveness_stays_up_while_catalog_is_down(self):
        client = TestClient(app)
        with patch("corpus.pilot_health.connect", side_effect=OperationalError("internal DSN")):
            self.assertEqual(client.get("/health/live").json(), {"status": "alive"})
            readiness = client.get("/health/ready")
        self.assertEqual(readiness.status_code, 503)
        self.assertEqual(readiness.json(), {"status": "unavailable", "component": "catalog"})

    def test_readiness_requires_the_native_snapshot(self):
        client = TestClient(app)
        with (
            patch("corpus.pilot_health.connect"),
            patch("corpus.pilot_health.public_native_run", return_value={
                "id": "missing", "sha256": "a" * 64, "status": "ready",
            }),
        ):
            readiness = client.get("/health/ready")
        self.assertEqual(readiness.status_code, 503)
        self.assertEqual(readiness.json(), {"status": "unavailable", "component": "artifacts"})


class PilotTracingTest(unittest.TestCase):
    def test_export_contains_route_template_and_excludes_request_data(self):
        provider = TracerProvider()
        self.addCleanup(provider.shutdown)
        exporter = InMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(exporter))

        with patch("corpus.pilot_tracing.tracer", provider.get_tracer(__name__)):
            response = TestClient(app).get(
                "/documents/private-fixture?note=trace-query",
                headers={"Authorization": "Bearer trace-token"},
            )
        self.assertEqual(response.status_code, 404)
        span, = exporter.get_finished_spans()
        self.assertEqual(response.headers["X-Trace-Id"], f"{span.context.trace_id:032x}")
        self.assertEqual(dict(span.attributes), {
            "http.request.method": "GET",
            "http.route": "/documents/{edition_id}",
            "http.response.status_code": 404,
        })
