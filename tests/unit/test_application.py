"""Testes de unidade dos casos de uso e utilitários."""

import json
import logging

import pytest

from pipeline_demo.application.dtos import QuoteCommand
from pipeline_demo.application.quote_shipping import QuoteShipping
from pipeline_demo.domain.errors import InvalidValue, ZoneNotFound
from pipeline_demo.domain.shipping import (
    Money,
    ServiceLevel,
    ShippingCalculator,
    ShippingZone,
    Weight,
)
from pipeline_demo.interfaces.http.rate_limit import RateLimitExceeded, SlidingWindowLimiter
from pipeline_demo.observability import JsonFormatter, mask_pii
from tests.fakes import InMemoryZoneRepository

pytestmark = pytest.mark.unit


def _zone() -> ShippingZone:
    return ShippingZone(
        code="SP-CAPITAL",
        name="Capital",
        base_fee=Money(1000),
        per_kg=Money(200),
        per_km=Money(1),
        max_weight=Weight(10_000),
    )


def test_quote_use_case_normalizes_zone_code() -> None:
    use_case = QuoteShipping(
        InMemoryZoneRepository([_zone()]),
        ShippingCalculator(),
    )
    result = use_case.execute(
        QuoteCommand(
            zone_code=" sp-capital ",
            weight_g=1500,
            distance_km=10,
            service_level="standard",
        )
    )
    assert result.zone_code == "SP-CAPITAL"
    assert result.weight_fee_cents == 400
    assert result.total_cents == 1410


def test_quote_use_case_unknown_zone() -> None:
    use_case = QuoteShipping(InMemoryZoneRepository([]), ShippingCalculator())
    with pytest.raises(ZoneNotFound):
        use_case.execute(
            QuoteCommand(
                zone_code="SUL",
                weight_g=100,
                distance_km=1,
                service_level=ServiceLevel.STANDARD.value,
            )
        )


def test_quote_use_case_invalid_service_level() -> None:
    use_case = QuoteShipping(InMemoryZoneRepository([_zone()]), ShippingCalculator())
    with pytest.raises(InvalidValue):
        use_case.execute(
            QuoteCommand(
                zone_code="SP-CAPITAL",
                weight_g=100,
                distance_km=1,
                service_level="drone",
            )
        )


def test_rate_limiter_prunes_old_window_and_resets() -> None:
    now = [1000.0]
    limiter = SlidingWindowLimiter(limit=2, window_seconds=60, clock=lambda: now[0])

    limiter.check("cliente")
    now[0] += 10
    limiter.check("cliente")
    with pytest.raises(RateLimitExceeded) as exc_info:
        limiter.check("cliente")
    assert exc_info.value.retry_after_seconds >= 1

    now[0] += 60
    limiter.check("cliente")
    limiter.reset()
    limiter.check("cliente")


def test_mask_pii_removes_email_cpf_and_card() -> None:
    raw = "contato ana@example.com CPF 123.456.789-01 cartao 4111 1111 1111 1111"
    masked = mask_pii(raw)
    assert "ana@example.com" not in masked
    assert "123.456.789-01" not in masked
    assert "1111" not in masked


def test_json_formatter_keeps_only_whitelisted_fields() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="teste",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="pedido de ana@example.com",
        args=(),
        exc_info=None,
    )
    record.email = "ana@example.com"  # type: ignore[attr-defined]
    payload = json.loads(formatter.format(record))

    assert payload["message"] == "pedido de [email]"
    assert "email" not in payload
    assert payload["level"] == "INFO"
