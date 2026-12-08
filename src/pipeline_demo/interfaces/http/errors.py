"""Erros HTTP no formato Problem Details (RFC 9457)."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from fastapi import Request
from fastapi.responses import JSONResponse

from pipeline_demo.observability import request_id_var


@dataclass
class ApiError(Exception):
    """Erro controlado que vira uma resposta Problem Details."""

    status: int
    title: str
    detail: str
    type_: str = "about:blank"
    headers: Mapping[str, str] = field(default_factory=dict)


def problem_response(
    request: Request,
    status: int,
    title: str,
    detail: str,
    type_: str = "about:blank",
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Monta a resposta sem vazar stack trace ou dados de entrada."""

    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        headers=dict(headers or {}),
        content={
            "type": type_,
            "title": title,
            "status": status,
            "detail": detail,
            "instance": request.url.path,
            "request_id": request_id_var.get(),
        },
    )
