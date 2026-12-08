"""Testes de contrato HTTP: autenticação, validação, erros e headers."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from pipeline_demo.config import Settings
from pipeline_demo.infrastructure.db import SqlZoneRepository
from pipeline_demo.main import create_app

pytestmark = pytest.mark.integration

VALID_BODY = {
    "zone_code": "SP-CAPITAL",
    "weight_g": 1200,
    "distance_km": 10,
    "service_level": "standard",
}


@pytest.fixture
def app_client(settings: Settings, repository: SqlZoneRepository) -> Iterator[TestClient]:
    with TestClient(create_app(settings=settings, zone_repository=repository)) as client:
        yield client


def test_health_is_public_and_checks_database(app_client: TestClient) -> None:
    response = app_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": "1.0.0",
        "checks": {"database": "ok"},
    }


def test_quote_happy_path(app_client: TestClient, auth_headers: dict[str, str]) -> None:
    response = app_client.post("/api/v1/shipping/quotes", json=VALID_BODY, headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "zone_code": "SP-CAPITAL",
        "service_level": "standard",
        "currency": "BRL",
        "base_fee_cents": 1290,
        "weight_fee_cents": 700,
        "distance_fee_cents": 20,
        "express_surcharge_cents": 0,
        "total_cents": 2010,
    }


def test_express_quote_has_surcharge(app_client: TestClient, auth_headers: dict[str, str]) -> None:
    body = {**VALID_BODY, "service_level": "express"}
    response = app_client.post("/api/v1/shipping/quotes", json=body, headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["express_surcharge_cents"] == 1005
    assert response.json()["total_cents"] == 3015


def test_lowercase_zone_is_normalized(app_client: TestClient, auth_headers: dict[str, str]) -> None:
    body = {**VALID_BODY, "zone_code": "sp-capital"}
    response = app_client.post("/api/v1/shipping/quotes", json=body, headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["zone_code"] == "SP-CAPITAL"


def test_missing_api_key_is_rejected(app_client: TestClient) -> None:
    response = app_client.post("/api/v1/shipping/quotes", json=VALID_BODY)

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["www-authenticate"] == "ApiKey"
    assert response.json()["detail"] == "Credencial ausente."


def test_wrong_api_key_is_rejected(app_client: TestClient) -> None:
    response = app_client.post(
        "/api/v1/shipping/quotes",
        json=VALID_BODY,
        headers={"X-API-Key": "chave-errada-1234567890"},
    )
    assert response.status_code == 401


def test_previous_key_allows_rotation(
    repository: SqlZoneRepository, auth_headers: dict[str, str]
) -> None:
    settings = Settings(
        app_env="test",
        api_key=SecretStr("nova-chave-0123456789"),
        previous_api_key=SecretStr(auth_headers["X-API-Key"]),
        rate_limit_per_minute=100,
    )
    with TestClient(create_app(settings=settings, zone_repository=repository)) as client:
        response = client.post("/api/v1/shipping/quotes", json=VALID_BODY, headers=auth_headers)
    assert response.status_code == 200


def test_insufficient_scope_is_forbidden(repository: SqlZoneRepository) -> None:
    settings = Settings(
        app_env="test",
        api_key=SecretStr("chave-valida-0123456789"),
        api_key_scopes="reports:read",
    )
    with TestClient(create_app(settings=settings, zone_repository=repository)) as client:
        response = client.post(
            "/api/v1/shipping/quotes",
            json=VALID_BODY,
            headers={"X-API-Key": "chave-valida-0123456789"},
        )
    assert response.status_code == 403
    assert response.json()["detail"] == "Escopo insuficiente."


@pytest.mark.parametrize(
    "body",
    [
        {**VALID_BODY, "extra": "campo não permitido"},
        {**VALID_BODY, "weight_g": 0},
        {**VALID_BODY, "distance_km": -1},
        {**VALID_BODY, "zone_code": "a"},
        {**VALID_BODY, "service_level": "drone"},
        {"zone_code": "SP-CAPITAL"},
    ],
)
def test_invalid_payload_is_rejected(
    app_client: TestClient, auth_headers: dict[str, str], body: dict[str, object]
) -> None:
    response = app_client.post("/api/v1/shipping/quotes", json=body, headers=auth_headers)
    assert response.status_code == 422
    assert "detail" in response.json()


def test_unknown_zone_returns_404(app_client: TestClient, auth_headers: dict[str, str]) -> None:
    body = {**VALID_BODY, "zone_code": "SUL"}
    response = app_client.post("/api/v1/shipping/quotes", json=body, headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["type"].endswith("zone-not-found")


def test_weight_above_zone_limit_returns_422(
    app_client: TestClient, auth_headers: dict[str, str]
) -> None:
    body = {**VALID_BODY, "weight_g": 30_001}
    response = app_client.post("/api/v1/shipping/quotes", json=body, headers=auth_headers)
    assert response.status_code == 422
    assert response.json()["type"].endswith("weight-limit")


def test_request_id_is_echoed_when_safe(
    app_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = app_client.get("/health", headers={"X-Request-Id": "req-abcdef123456"})
    assert response.headers["x-request-id"] == "req-abcdef123456"


def test_request_id_is_replaced_when_unsafe(app_client: TestClient) -> None:
    response = app_client.get("/health", headers={"X-Request-Id": "a b c"})
    assert response.headers["x-request-id"] != "a b c"
    assert len(response.headers["x-request-id"]) == 32


def test_security_headers_are_present(app_client: TestClient) -> None:
    response = app_client.get("/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "max-age=31536000" in response.headers["strict-transport-security"]


def test_payload_limit_returns_413(repository: SqlZoneRepository) -> None:
    settings = Settings(
        app_env="test",
        api_key=SecretStr("chave-valida-0123456789"),
        max_body_bytes=1024,
    )
    with TestClient(create_app(settings=settings, zone_repository=repository)) as client:
        response = client.post(
            "/api/v1/shipping/quotes",
            content=b"x" * 2048,
            headers={
                "X-API-Key": "chave-valida-0123456789",
                "Content-Type": "application/json",
            },
        )
    assert response.status_code == 413
    assert response.json()["title"] == "Payload muito grande"


def test_rate_limit_returns_429(
    repository: SqlZoneRepository, auth_headers: dict[str, str]
) -> None:
    settings = Settings(
        app_env="test",
        api_key=SecretStr(auth_headers["X-API-Key"]),
        rate_limit_per_minute=2,
    )
    with TestClient(create_app(settings=settings, zone_repository=repository)) as client:
        first = client.post("/api/v1/shipping/quotes", json=VALID_BODY, headers=auth_headers)
        second = client.post("/api/v1/shipping/quotes", json=VALID_BODY, headers=auth_headers)
        third = client.post("/api/v1/shipping/quotes", json=VALID_BODY, headers=auth_headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.headers["retry-after"].isdigit()


def test_unexpected_error_is_generic(
    repository: SqlZoneRepository, auth_headers: dict[str, str]
) -> None:
    class BoomRepository:
        def get_by_code(self, code: str) -> None:
            raise RuntimeError("detalhe interno com senha=123")

        def ping(self) -> None:
            raise RuntimeError("detalhe interno")

    settings = Settings(
        app_env="test",
        api_key=SecretStr(auth_headers["X-API-Key"]),
    )
    app = create_app(settings=settings, zone_repository=BoomRepository())  # type: ignore[arg-type]
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/api/v1/shipping/quotes", json=VALID_BODY, headers=auth_headers)

    assert response.status_code == 500
    assert response.json()["detail"] == "Erro interno. Informe o request_id ao suporte."
    assert "senha" not in response.text


def test_health_returns_503_when_database_is_down(
    auth_headers: dict[str, str],
) -> None:
    class DownRepository:
        def get_by_code(self, code: str) -> None:
            return None

        def ping(self) -> None:
            raise ConnectionError("postgres://user:segredo@host/db indisponível")

    settings = Settings(
        app_env="test",
        api_key=SecretStr(auth_headers["X-API-Key"]),
    )
    app = create_app(settings=settings, zone_repository=DownRepository())  # type: ignore[arg-type]
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert "segredo" not in response.text


def test_openapi_exposes_contract(app_client: TestClient) -> None:
    response = app_client.get("/openapi.json")

    assert response.status_code == 200
    document = response.json()
    assert "/api/v1/shipping/quotes" in document["paths"]
    assert document["info"]["version"] == "1.0.0"
