"""Caso de uso: cotar frete."""

from pipeline_demo.application.dtos import QuoteCommand, QuoteResult
from pipeline_demo.application.ports import ZoneRepository
from pipeline_demo.domain.errors import InvalidValue, ZoneNotFound
from pipeline_demo.domain.shipping import (
    Distance,
    QuoteRequest,
    ServiceLevel,
    ShippingCalculator,
    Weight,
)


class QuoteShipping:
    """Orquestra repositório e domínio; não conhece HTTP nem banco."""

    def __init__(self, zones: ZoneRepository, calculator: ShippingCalculator) -> None:
        self._zones = zones
        self._calculator = calculator

    def execute(self, command: QuoteCommand) -> QuoteResult:
        try:
            service_level = ServiceLevel(command.service_level)
        except ValueError as exc:
            raise InvalidValue("Nível de serviço inválido.") from exc

        request = QuoteRequest(
            zone_code=command.zone_code.strip().upper(),
            weight=Weight(command.weight_g),
            distance=Distance(command.distance_km),
            service_level=service_level,
        )

        zone = self._zones.get_by_code(request.zone_code)
        if zone is None:
            raise ZoneNotFound(f"Zona de frete '{request.zone_code}' não encontrada.")

        quote = self._calculator.calculate(request, zone)
        return QuoteResult(
            zone_code=quote.zone_code,
            service_level=quote.service_level.value,
            currency=quote.currency,
            base_fee_cents=quote.base_fee.cents,
            weight_fee_cents=quote.weight_fee.cents,
            distance_fee_cents=quote.distance_fee.cents,
            express_surcharge_cents=quote.express_surcharge.cents,
            total_cents=quote.total.cents,
        )
