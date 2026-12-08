"""Rotas HTTP e dependências de apresentação."""

import logging
import re
import time
import uuid
from dataclasses import asdict
from typing import Annotated, Any, Final, cast

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint

from pipeline_demo.application.dtos import QuoteCommand
from pipeline_demo.application.health import CheckHealth
from pipeline_demo.application.quote_shipping import QuoteShipping
from pipeline_demo.config import Settings
from pipeline_demo.domain.errors import (
    InvalidValue,
    WeightLimitExceeded,
    ZoneMismatch,
    ZoneNotFound,
)
from pipeline_demo.interfaces.http.auth import Principal, require_scope
from pipeline_demo.interfaces.http.errors import ApiError, problem_response
from pipeline_demo.interfaces.http.rate_limit import RateLimitExceeded, SlidingWindowLimiter
from pipeline_demo.interfaces.http.schemas import (
    HealthResponseModel,
    ProblemDetailModel,
    QuoteRequestModel,
    QuoteResponseModel,
)
from pipeline_demo.observability import request_id_var

logger = logging.getLogger(__name__)

_REQUEST_ID: Final = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_PROBLEM_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    401: {"model": ProblemDetailModel},
    403: {"model": ProblemDetailModel},
    404: {"model": ProblemDetailModel},
    422: {"model": ProblemDetailModel},
    429: {"model": ProblemDetailModel},
    500: {"model": ProblemDetailModel},
    503: {"model": ProblemDetailModel},
}


def _settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def _quote_use_case(request: Request) -> QuoteShipping:
    use_case = getattr(request.app.state, "quote_use_case", None)
    if use_case is None:
        raise ApiError(
            status=503,
            title="Serviço indisponível",
            detail="Serviço ainda não inicializado.",
        )
    return cast(QuoteShipping, use_case)


def _health_check(request: Request) -> CheckHealth:
    check = getattr(request.app.state, "health_check", None)
    if check is None:
        raise ApiError(
            status=503,
            title="Serviço indisponível",
            detail="Serviço ainda não inicializado.",
        )
    return cast(CheckHealth, check)


def enforce_rate_limit(
    request: Request,
    principal: Annotated[Principal, Depends(require_scope("shipping:quote"))],
) -> None:
    """Aplica o limite por identidade depois da autenticação."""

    limiter = cast(SlidingWindowLimiter, request.app.state.limiter)
    try:
        limiter.check(principal.subject)
    except RateLimitExceeded as exc:
        raise ApiError(
            status=429,
            title="Muitas requisições",
            detail="Limite de requisições excedido. Tente novamente em instantes.",
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc


def build_router() -> APIRouter:
    router = APIRouter()

    @router.get(
        "/health",
        response_model=HealthResponseModel,
        responses={503: _PROBLEM_RESPONSES[503]},
        tags=["operacao"],
        summary="Liveness/readiness com verificação do banco",
    )
    def health(
        check: Annotated[CheckHealth, Depends(_health_check)],
    ) -> HealthResponseModel:
        try:
            status = check.execute()
        except Exception as exc:
            # Não logamos a mensagem da exceção: o DSN pode conter credencial.
            logger.warning("health_check_failed", extra={"event": "health_check_failed"})
            raise ApiError(
                status=503,
                title="Serviço indisponível",
                detail="Dependência indisponível.",
            ) from exc
        return HealthResponseModel(
            status="ok",
            version=status.version,
            checks={"database": status.database},
        )

    @router.post(
        "/api/v1/shipping/quotes",
        response_model=QuoteResponseModel,
        responses=_PROBLEM_RESPONSES,
        dependencies=[Depends(enforce_rate_limit)],
        tags=["frete"],
        summary="Calcula o frete de um pedido da loja_01",
        operation_id="quoteShipping",
    )
    def quote(
        payload: QuoteRequestModel,
        use_case: Annotated[QuoteShipping, Depends(_quote_use_case)],
    ) -> QuoteResponseModel:
        result = use_case.execute(
            QuoteCommand(
                zone_code=payload.zone_code,
                weight_g=payload.weight_g,
                distance_km=payload.distance_km,
                service_level=payload.service_level.value,
            )
        )
        return QuoteResponseModel.model_validate(asdict(result))

    return router


def _request_id(headers_value: str | None) -> str:
    if headers_value is not None and _REQUEST_ID.fullmatch(headers_value):
        return headers_value
    return uuid.uuid4().hex


def _security_headers(path: str) -> dict[str, str]:
    if path.startswith(("/docs", "/redoc", "/openapi.json")):
        csp = (
            "default-src 'self' https://cdn.jsdelivr.net; "
            "script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://fastapi.tiangolo.com; "
            "frame-ancestors 'none'; base-uri 'none'"
        )
    else:
        csp = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return {
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": csp,
        "Cache-Control": "no-store",
        "Cross-Origin-Resource-Policy": "same-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    }


def _decorate(response: Response, path: str, request_id: str) -> None:
    for header, value in _security_headers(path).items():
        response.headers.setdefault(header, value)
    response.headers["X-Request-Id"] = request_id


def register_middlewares(app: FastAPI, settings: Settings) -> None:
    """Registra request_id, limite de payload, headers e log de acesso."""

    @app.middleware("http")
    async def pipeline(request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = _request_id(request.headers.get("X-Request-Id"))
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            content_length = request.headers.get("content-length")
            too_large = False
            response: Response
            if content_length is not None:
                try:
                    too_large = int(content_length) > settings.max_body_bytes
                except ValueError:
                    too_large = False

            if too_large:
                response = problem_response(
                    request,
                    status=413,
                    title="Payload muito grande",
                    detail=f"Limite de {settings.max_body_bytes} bytes excedido.",
                )
            else:
                response = await call_next(request)
            status_code = response.status_code
            _decorate(response, request.url.path, request_id)
            return response
        finally:
            logger.info(
                "http_request",
                extra={
                    "event": "http_request",
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            request_id_var.reset(token)


def register_exception_handlers(app: FastAPI) -> None:
    """Converte exceções em Problem Details sem expor detalhe técnico."""

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return problem_response(
            request,
            status=exc.status,
            title=exc.title,
            detail=exc.detail,
            type_=exc.type_,
            headers=exc.headers,
        )

    @app.exception_handler(ZoneNotFound)
    async def handle_zone_not_found(request: Request, exc: ZoneNotFound) -> JSONResponse:
        return problem_response(
            request,
            status=404,
            title="Zona não encontrada",
            detail=str(exc),
            type_="https://loja01.example/problems/zone-not-found",
        )

    @app.exception_handler(WeightLimitExceeded)
    async def handle_weight_limit(request: Request, exc: WeightLimitExceeded) -> JSONResponse:
        return problem_response(
            request,
            status=422,
            title="Peso acima do limite",
            detail=str(exc),
            type_="https://loja01.example/problems/weight-limit",
        )

    @app.exception_handler(InvalidValue)
    async def handle_invalid_value(request: Request, exc: InvalidValue) -> JSONResponse:
        return problem_response(
            request,
            status=422,
            title="Requisição inválida",
            detail="Um ou mais parâmetros são inválidos.",
            type_="https://loja01.example/problems/invalid-value",
        )

    @app.exception_handler(ZoneMismatch)
    async def handle_zone_mismatch(request: Request, exc: ZoneMismatch) -> JSONResponse:
        logger.error("zone_mismatch", extra={"event": "zone_mismatch"})
        return problem_response(
            request,
            status=500,
            title="Erro interno",
            detail="Erro interno. Informe o request_id ao suporte.",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", extra={"event": "unhandled_error"})
        return problem_response(
            request,
            status=500,
            title="Erro interno",
            detail="Erro interno. Informe o request_id ao suporte.",
        )
