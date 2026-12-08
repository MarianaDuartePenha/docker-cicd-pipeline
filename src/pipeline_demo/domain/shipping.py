"""Domínio puro de cotação de frete da loja_01.

Nenhuma dependência externa: apenas a biblioteca padrão. Todos os valores são
inteiros (centavos e gramas) para eliminar erro de ponto flutuante em dinheiro.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from pipeline_demo.domain.errors import InvalidValue, WeightLimitExceeded, ZoneMismatch

_ZONE_CODE = re.compile(r"^[A-Z0-9_-]{2,16}$")


class ServiceLevel(StrEnum):
    """Nível de serviço contratado."""

    STANDARD = "standard"
    EXPRESS = "express"


@dataclass(frozen=True, slots=True)
class Money:
    """Valor monetário em centavos, sempre não negativo."""

    cents: int

    def __post_init__(self) -> None:
        if isinstance(self.cents, bool) or not isinstance(self.cents, int):
            raise InvalidValue("Valor monetário deve ser inteiro em centavos.")
        if self.cents < 0:
            raise InvalidValue("Valor monetário não pode ser negativo.")

    def __add__(self, other: Money) -> Money:
        return Money(self.cents + other.cents)

    def __mul__(self, factor: int) -> Money:
        if isinstance(factor, bool) or not isinstance(factor, int) or factor < 0:
            raise InvalidValue("Multiplicador monetário deve ser inteiro não negativo.")
        return Money(self.cents * factor)

    def __str__(self) -> str:
        return f"R$ {self.cents // 100},{self.cents % 100:02d}"


@dataclass(frozen=True, slots=True)
class Weight:
    """Peso em gramas, limitado a 1 tonelada."""

    grams: int

    def __post_init__(self) -> None:
        if isinstance(self.grams, bool) or not isinstance(self.grams, int):
            raise InvalidValue("Peso deve ser inteiro em gramas.")
        if not 0 < self.grams <= 1_000_000:
            raise InvalidValue("Peso deve estar entre 1 g e 1.000.000 g.")

    @property
    def kg_ceiled(self) -> int:
        """Quilos arredondados para cima, como praticado por transportadoras."""

        return (self.grams + 999) // 1000


@dataclass(frozen=True, slots=True)
class Distance:
    """Distância rodoviária em quilômetros."""

    km: int

    def __post_init__(self) -> None:
        if isinstance(self.km, bool) or not isinstance(self.km, int):
            raise InvalidValue("Distância deve ser inteira em quilômetros.")
        if not 0 < self.km <= 10_000:
            raise InvalidValue("Distância deve estar entre 1 km e 10.000 km.")


@dataclass(frozen=True, slots=True)
class ShippingZone:
    """Parâmetros comerciais de uma zona de entrega."""

    code: str
    name: str
    base_fee: Money
    per_kg: Money
    per_km: Money
    max_weight: Weight

    def __post_init__(self) -> None:
        if not _ZONE_CODE.fullmatch(self.code):
            raise InvalidValue("Código de zona inválido.")
        if not self.name.strip():
            raise InvalidValue("Nome da zona é obrigatório.")


@dataclass(frozen=True, slots=True)
class QuoteRequest:
    """Entrada do cálculo de frete."""

    zone_code: str
    weight: Weight
    distance: Distance
    service_level: ServiceLevel


@dataclass(frozen=True, slots=True)
class Quote:
    """Resultado detalhado, com a composição do preço."""

    zone_code: str
    service_level: ServiceLevel
    base_fee: Money
    weight_fee: Money
    distance_fee: Money
    express_surcharge: Money
    total: Money

    @property
    def currency(self) -> str:
        return "BRL"


class ShippingCalculator:
    """Calcula o frete a partir da zona e do pedido."""

    EXPRESS_NUMERATOR = 3
    EXPRESS_DENOMINATOR = 2

    def calculate(self, request: QuoteRequest, zone: ShippingZone) -> Quote:
        """Aplica a tabela da zona e o adicional de 50% para expresso."""

        if request.zone_code != zone.code:
            raise ZoneMismatch("Zona carregada difere da zona solicitada.")
        if request.weight.grams > zone.max_weight.grams:
            raise WeightLimitExceeded(
                f"Peso acima do limite da zona {zone.code}: {zone.max_weight.grams} g."
            )

        weight_fee = zone.per_kg * request.weight.kg_ceiled
        distance_fee = zone.per_km * request.distance.km
        subtotal = zone.base_fee + weight_fee + distance_fee

        if request.service_level is ServiceLevel.EXPRESS:
            # 50% arredondado para cima, em centavos inteiros.
            surcharge = Money((subtotal.cents + 1) // 2)
        else:
            surcharge = Money(0)

        return Quote(
            zone_code=zone.code,
            service_level=request.service_level,
            base_fee=zone.base_fee,
            weight_fee=weight_fee,
            distance_fee=distance_fee,
            express_surcharge=surcharge,
            total=subtotal + surcharge,
        )
