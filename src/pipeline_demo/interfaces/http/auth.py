"""Autenticação por API key com escopo explícito e comparação em tempo constante."""

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader
from pydantic import SecretStr

from pipeline_demo.config import Settings
from pipeline_demo.interfaces.http.errors import ApiError

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False, scheme_name="ApiKeyAuth")


@dataclass(frozen=True, slots=True)
class Principal:
    """Identidade derivada da credencial; nunca contém a credencial em claro."""

    subject: str
    scopes: frozenset[str]


def _matches(provided: str, expected: SecretStr) -> bool:
    return hmac.compare_digest(provided.encode(), expected.get_secret_value().encode())


def require_api_key(
    request: Request,
    provided: Annotated[str | None, Depends(api_key_header)],
) -> Principal:
    """Valida a API key contra a atual e a anterior (rotação sem downtime)."""

    settings = cast(Settings, request.app.state.settings)
    if not provided:
        raise ApiError(
            status=401,
            title="Não autenticado",
            detail="Credencial ausente.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    candidates = [settings.api_key]
    if settings.previous_api_key is not None:
        candidates.append(settings.previous_api_key)

    if not any(_matches(provided, candidate) for candidate in candidates):
        raise ApiError(
            status=401,
            title="Não autenticado",
            detail="Credencial inválida.",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    fingerprint = hashlib.sha256(provided.encode()).hexdigest()[:12]
    return Principal(subject=f"key-{fingerprint}", scopes=settings.scopes())


def require_scope(scope: str) -> Callable[..., Principal]:
    """Garante autorização explícita para o escopo antes de qualquer regra de negócio."""

    def dependency(
        principal: Annotated[Principal, Depends(require_api_key)],
    ) -> Principal:
        if scope not in principal.scopes:
            raise ApiError(
                status=403,
                title="Acesso negado",
                detail="Escopo insuficiente.",
            )
        return principal

    return dependency
