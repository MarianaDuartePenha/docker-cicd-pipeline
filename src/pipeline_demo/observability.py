"""Logs estruturados em JSON, com mascaramento de PII e request_id."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from typing import Any, Final

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+", re.IGNORECASE)
_CPF: Final = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
_CARD: Final = re.compile(r"\b(?:\d[ -]?){13,19}\b")

_SAFE_EXTRA_FIELDS: Final = (
    "event",
    "method",
    "path",
    "status_code",
    "duration_ms",
    "version",
)


def mask_pii(value: str) -> str:
    """Remove e-mail, CPF e cartão de qualquer texto que vá para o log."""

    masked = _EMAIL.sub("[email]", value)
    masked = _CPF.sub("[cpf]", masked)
    return _CARD.sub("[cartao]", masked)


class JsonFormatter(logging.Formatter):
    """Serializa cada registro em uma linha JSON sem campos arbitrários."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": mask_pii(record.getMessage()),
            "request_id": request_id_var.get(),
        }
        for field in _SAFE_EXTRA_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = mask_pii(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configura o root logger com um único handler JSON em stdout."""

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())
    # O access log padrão do uvicorn é texto livre; usamos o nosso, estruturado.
    logging.getLogger("uvicorn.access").disabled = True
