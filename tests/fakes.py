"""Fakes de teste (implementações em memória das portas)."""

from pipeline_demo.domain.shipping import ShippingZone


class InMemoryZoneRepository:
    def __init__(self, zones: list[ShippingZone]) -> None:
        self._zones = {zone.code: zone for zone in zones}
        self.pinged = False
        self.fail_ping = False

    def get_by_code(self, code: str) -> ShippingZone | None:
        return self._zones.get(code)

    def ping(self) -> None:
        self.pinged = True
        if self.fail_ping:
            raise ConnectionError("banco indisponível")
