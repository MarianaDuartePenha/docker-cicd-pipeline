"""Portas (interfaces) que a infraestrutura deve implementar."""

from typing import Protocol

from pipeline_demo.domain.shipping import ShippingZone


class ZoneRepository(Protocol):
    """Leitura de zonas de frete e verificação de saúde da dependência."""

    def get_by_code(self, code: str) -> ShippingZone | None:
        """Retorna a zona ou ``None`` quando não existir."""

    def ping(self) -> None:
        """Falha se o banco não estiver acessível."""
