"""Caso de uso: verificar saúde do serviço e do banco."""

from pipeline_demo.application.dtos import HealthStatus
from pipeline_demo.application.ports import ZoneRepository


class CheckHealth:
    """Executa um ``SELECT 1`` via porta de repositório."""

    def __init__(self, zones: ZoneRepository, version: str) -> None:
        self._zones = zones
        self._version = version

    def execute(self) -> HealthStatus:
        self._zones.ping()
        return HealthStatus(status="ok", version=self._version, database="ok")
