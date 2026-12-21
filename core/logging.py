import json
import logging
from datetime import UTC, datetime

from .request_context import get_request_id


class JsonFormatter(logging.Formatter):
    """One JSON object per log line, with the request ID when available."""

    extra_fields = (
        "user_id",
        "tenant_id",
        "http_method",
        "path",
        "status_code",
        "duration_ms",
    )

    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": get_request_id() or getattr(record, "request_id", None),
        }
        for field in self.extra_fields:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)
