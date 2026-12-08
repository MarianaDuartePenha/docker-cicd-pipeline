"""Composition root: única camada que conhece todas as implementações."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from pipeline_demo.application.health import CheckHealth
from pipeline_demo.application.ports import ZoneRepository
from pipeline_demo.application.quote_shipping import QuoteShipping
from pipeline_demo.config import Settings, get_settings
from pipeline_demo.domain.shipping import ShippingCalculator
from pipeline_demo.infrastructure.db import (
    SqlZoneRepository,
    build_engine,
    run_migrations,
)
from pipeline_demo.interfaces.http.api import (
    build_router,
    register_exception_handlers,
    register_middlewares,
)
from pipeline_demo.interfaces.http.errors import problem_response
from pipeline_demo.interfaces.http.rate_limit import SlidingWindowLimiter
from pipeline_demo.observability import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = cast(Settings, app.state.settings)
    repository = cast(ZoneRepository | None, app.state.zone_repository)

    if repository is None:
        engine = build_engine(settings.database_url)
        app.state.engine = engine
        if settings.auto_migrate:
            run_migrations(engine)
        repository = SqlZoneRepository(engine)

    app.state.quote_use_case = QuoteShipping(repository, ShippingCalculator())
    app.state.health_check = CheckHealth(repository, settings.app_version)
    try:
        yield
    finally:
        current_engine = cast(Engine | None, app.state.engine)
        if current_engine is not None:
            current_engine.dispose()


def create_app(
    settings: Settings | None = None,
    zone_repository: ZoneRepository | None = None,
) -> FastAPI:
    """Monta a aplicação; em testes injetamos repositório e settings."""

    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="loja_01 — Cotação de Frete",
        version=settings.app_version,
        description="Serviço de demonstração com Docker multi-stage e gates de CI/CD.",
        lifespan=_lifespan,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.app_env != "production" else None,
    )
    app.state.settings = settings
    app.state.zone_repository = zone_repository
    app.state.engine = None
    app.state.limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)

    register_middlewares(app, settings)
    register_exception_handlers(app)
    app.include_router(build_router())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Loga apenas o evento, nunca os valores recebidos (evita PII em log).
        logger.info(
            "validation_error",
            extra={"event": "validation_error", "path": request.url.path},
        )
        return problem_response(
            request,
            status=422,
            title="Requisição inválida",
            detail="Corpo ou parâmetros inválidos. Consulte o schema da API.",
            type_="https://loja01.example/problems/validation",
        )

    return app


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(
        "pipeline_demo.main:create_app",
        factory=True,
        host="127.0.0.1",
        port=8000,
    )
