"""Erros de domínio do cálculo de frete."""


class DomainError(Exception):
    """Base para erros de regra de negócio."""

    code = "domain_error"


class InvalidValue(DomainError):
    """Valor inválido para um value object."""

    code = "invalid_value"


class ZoneNotFound(DomainError):
    """Zona de frete inexistente."""

    code = "zone_not_found"


class ZoneMismatch(DomainError):
    """A zona carregada não corresponde à solicitada."""

    code = "zone_mismatch"


class WeightLimitExceeded(DomainError):
    """Peso acima do limite operacional da zona."""

    code = "weight_limit_exceeded"
