"""Testes de unidade do domínio de frete (sem I/O)."""

import pytest

from pipeline_demo.domain.errors import (
    InvalidValue,
    WeightLimitExceeded,
    ZoneMismatch,
)
from pipeline_demo.domain.shipping import (
    Distance,
    Money,
    QuoteRequest,
    ServiceLevel,
    ShippingCalculator,
    ShippingZone,
    Weight,
)

pytestmark = pytest.mark.unit


def make_zone() -> ShippingZone:
    return ShippingZone(
        code="SP-CAPITAL",
        name="São Paulo - Capital",
        base_fee=Money(1290),
        per_kg=Money(350),
        per_km=Money(2),
        max_weight=Weight(30_000),
    )


@pytest.mark.parametrize(
    ("grams", "expected_kg"),
    [(1, 1), (999, 1), (1000, 1), (1001, 2), (2500, 3), (30_000, 30)],
)
def test_weight_is_ceiled_to_whole_kilograms(grams: int, expected_kg: int) -> None:
    assert Weight(grams).kg_ceiled == expected_kg


def test_money_rejects_negative_and_bool() -> None:
    with pytest.raises(InvalidValue):
        Money(-1)
    with pytest.raises(InvalidValue):
        Money(True)  # type: ignore[arg-type]


def test_money_formats_brazilian_real() -> None:
    assert str(Money(12345)) == "R$ 123,45"


def test_money_multiplication_rejects_negative_factor() -> None:
    with pytest.raises(InvalidValue):
        Money(100) * -1


def test_weight_and_distance_limits() -> None:
    with pytest.raises(InvalidValue):
        Weight(0)
    with pytest.raises(InvalidValue):
        Distance(0)
    with pytest.raises(InvalidValue):
        Distance(10_001)


def test_zone_requires_valid_code_and_name() -> None:
    with pytest.raises(InvalidValue):
        ShippingZone(
            code="a",
            name="Zona",
            base_fee=Money(0),
            per_kg=Money(0),
            per_km=Money(0),
            max_weight=Weight(1),
        )
    with pytest.raises(InvalidValue):
        ShippingZone(
            code="OK",
            name="  ",
            base_fee=Money(0),
            per_kg=Money(0),
            per_km=Money(0),
            max_weight=Weight(1),
        )


def test_standard_quote_breakdown() -> None:
    request = QuoteRequest(
        zone_code="SP-CAPITAL",
        weight=Weight(1200),
        distance=Distance(10),
        service_level=ServiceLevel.STANDARD,
    )
    quote = ShippingCalculator().calculate(request, make_zone())

    assert quote.base_fee.cents == 1290
    assert quote.weight_fee.cents == 700
    assert quote.distance_fee.cents == 20
    assert quote.express_surcharge.cents == 0
    assert quote.total.cents == 2010
    assert quote.currency == "BRL"


@pytest.mark.parametrize(
    ("subtotal_expected", "surcharge_expected"),
    [(2010, 1005), (2011, 1006)],
)
def test_express_adds_fifty_percent_rounded_up(
    subtotal_expected: int, surcharge_expected: int
) -> None:
    zone = ShippingZone(
        code="SP-CAPITAL",
        name="Capital",
        base_fee=Money(subtotal_expected),
        per_kg=Money(0),
        per_km=Money(0),
        max_weight=Weight(1000),
    )
    request = QuoteRequest(
        zone_code="SP-CAPITAL",
        weight=Weight(500),
        distance=Distance(1),
        service_level=ServiceLevel.EXPRESS,
    )
    quote = ShippingCalculator().calculate(request, zone)
    assert quote.express_surcharge.cents == surcharge_expected
    assert quote.total.cents == subtotal_expected + surcharge_expected


def test_weight_above_zone_limit_is_rejected() -> None:
    request = QuoteRequest(
        zone_code="SP-CAPITAL",
        weight=Weight(30_001),
        distance=Distance(1),
        service_level=ServiceLevel.STANDARD,
    )
    with pytest.raises(WeightLimitExceeded):
        ShippingCalculator().calculate(request, make_zone())


def test_zone_mismatch_is_rejected() -> None:
    request = QuoteRequest(
        zone_code="NORTE",
        weight=Weight(100),
        distance=Distance(1),
        service_level=ServiceLevel.STANDARD,
    )
    with pytest.raises(ZoneMismatch):
        ShippingCalculator().calculate(request, make_zone())
