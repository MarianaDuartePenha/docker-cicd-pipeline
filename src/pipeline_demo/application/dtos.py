"""DTOs de entrada e saída da camada de aplicação."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class QuoteCommand:
    """Comando de cotação recebido da interface."""

    zone_code: str
    weight_g: int
    distance_km: int
    service_level: str


@dataclass(frozen=True, slots=True)
class QuoteResult:
    """Cotação pronta para serialização."""

    zone_code: str
    service_level: str
    currency: str
    base_fee_cents: int
    weight_fee_cents: int
    distance_fee_cents: int
    express_surcharge_cents: int
    total_cents: int


@dataclass(frozen=True, slots=True)
class HealthStatus:
    """Resultado do health check com dependências."""

    status: str
    version: str
    database: str
