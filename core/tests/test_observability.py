import json
import logging

from django.test import RequestFactory, TestCase

from core.logging import JsonFormatter
from core.middleware import RequestIDMiddleware
from core.request_context import get_request_id, reset_request_id, set_request_id


class RequestIDTests(TestCase):
    def test_response_has_generated_request_id(self):
        response = self.client.get("/api/accounts/auth/me/")

        self.assertEqual(response.status_code, 401)
        request_id = response["X-Request-ID"]
        self.assertEqual(len(request_id), 32)
        self.assertIsNone(get_request_id())

    def test_response_echoes_incoming_request_id(self):
        response = self.client.get("/api/accounts/auth/me/", HTTP_X_REQUEST_ID="client-req-1")

        self.assertEqual(response["X-Request-ID"], "client-req-1")
        self.assertIsNone(get_request_id())

    def test_each_request_gets_a_different_request_id(self):
        first = self.client.get("/api/accounts/auth/me/")
        second = self.client.get("/api/accounts/auth/me/")

        self.assertNotEqual(first["X-Request-ID"], second["X-Request-ID"])

    def test_valid_request_id_at_64_chars_is_echoed(self):
        value = "A" * 60 + "._-9"
        response = self.client.get("/api/accounts/auth/me/", HTTP_X_REQUEST_ID=value)

        self.assertEqual(response["X-Request-ID"], value)

    def test_too_long_request_id_is_replaced(self):
        value = "a" * 65
        response = self.client.get("/api/accounts/auth/me/", HTTP_X_REQUEST_ID=value)

        self.assertNotEqual(response["X-Request-ID"], value)
        self.assertEqual(len(response["X-Request-ID"]), 32)

    def test_request_id_with_other_characters_is_replaced(self):
        for value in ["bad<script>", "has space", "semi;colon"]:
            response = self.client.get("/api/accounts/auth/me/", HTTP_X_REQUEST_ID=value)
            self.assertNotEqual(response["X-Request-ID"], value)
            self.assertEqual(len(response["X-Request-ID"]), 32)

    def test_request_log_does_not_include_query_string(self):
        def get_response(request):
            from django.http import JsonResponse

            return JsonResponse({"ok": True})

        middleware = RequestIDMiddleware(get_response)
        request = RequestFactory().get("/api/members/?search=9800000001&phone=9800000002")

        with self.assertLogs("gymcms.request", level="INFO") as captured:
            middleware(request)

        record = captured.records[0]
        self.assertEqual(record.path, "/api/members/")
        output = JsonFormatter().format(record)
        self.assertNotIn("9800000001", output)
        self.assertNotIn("search=", output)
        self.assertNotIn("?", output)
        self.assertIn('"path": "/api/members/"', output)

    def test_middleware_logs_method_path_status_and_duration(self):
        def get_response(request):
            from django.http import JsonResponse

            return JsonResponse({"ok": True})

        middleware = RequestIDMiddleware(get_response)
        request = RequestFactory().post("/api/payments/")

        with self.assertLogs("gymcms.request", level="INFO") as captured:
            response = middleware(request)

        self.assertEqual(response.status_code, 200)
        record = captured.records[0]
        self.assertEqual(record.http_method, "POST")
        self.assertEqual(record.path, "/api/payments/")
        self.assertEqual(record.status_code, 200)
        self.assertGreaterEqual(record.duration_ms, 0)
        self.assertEqual(str(record.request_id), response["X-Request-ID"])
        self.assertIsNone(get_request_id())


class JsonFormatterTests(TestCase):
    def test_formatter_writes_json_with_request_id(self):
        token = set_request_id("req-abc")
        try:
            record = logging.LogRecord(
                name="gymcms.request",
                level=logging.INFO,
                pathname=__file__,
                lineno=1,
                msg="request completed",
                args=(),
                exc_info=None,
            )
            record.http_method = "GET"
            record.path = "/api/dashboard/"
            record.status_code = 200
            record.duration_ms = 12.5
            output = json.loads(JsonFormatter().format(record))
        finally:
            reset_request_id(token)

        self.assertEqual(output["level"], "INFO")
        self.assertEqual(output["logger"], "gymcms.request")
        self.assertEqual(output["message"], "request completed")
        self.assertEqual(output["request_id"], "req-abc")
        self.assertEqual(output["http_method"], "GET")
        self.assertEqual(output["path"], "/api/dashboard/")
        self.assertEqual(output["status_code"], 200)
        self.assertEqual(output["duration_ms"], 12.5)
        self.assertIn("timestamp", output)

    def test_formatter_includes_exception_text(self):
        try:
            raise ValueError("boom")
        except ValueError:
            import sys

            record = logging.LogRecord(
                name="gymcms.test",
                level=logging.ERROR,
                pathname=__file__,
                lineno=1,
                msg="failed",
                args=(),
                exc_info=sys.exc_info(),
            )
        output = json.loads(JsonFormatter().format(record))

        self.assertIsNone(output["request_id"])
        self.assertIn("ValueError: boom", output["exception"])


class HealthAndErrorHandlingTests(TestCase):
    def test_health_endpoint_is_public(self):
        from rest_framework.test import APIClient

        response = APIClient().get("/api/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ok")

    def test_unexpected_exception_returns_safe_json_envelope(self):
        from core.exceptions import envelope_exception_handler

        response = envelope_exception_handler(RuntimeError("secret detail"), {})

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data["code"], "server_error")
        self.assertNotIn("secret detail", str(response.data))
