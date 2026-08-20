"""Structured JSON logging with PII/secret redaction (ARCH §21–22).

Redaction runs as a logging Filter attached to the handler, so every record —
including third-party library noise — passes through it before emission.
"""

import json
import logging
import re
from datetime import UTC, datetime

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Secret-ish key names are enumerated deliberately: broad `\w*key` matching would
# also redact useful debug context like `idempotency_key=` or `email_hash=`.
SECRET_KV_RE = re.compile(
    r"(?i)\b([\w-]*(?:token|secret|passwd|password"
    r"|api[_-]?key|master[_-]?key|private[_-]?key|access[_-]?key"
    r"|credentials?|auth(?:orization)?))\b"
    r"(\s*[:=]\s*)(?:Bearer\s+[^\s,;]+|[^\s,;]+)"
)
EMAIL_PLACEHOLDER = "[redacted:email]"
SECRET_REPLACEMENT = r"\1\2[redacted:secret]"


def redact_text(text: str) -> str:
    text = EMAIL_RE.sub(EMAIL_PLACEHOLDER, text)
    return SECRET_KV_RE.sub(SECRET_REPLACEMENT, text)


class PiiRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_text(record.getMessage())
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(PiiRedactionFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
