"""Configuração via variáveis de ambiente.

Nenhum segredo tem valor padrão: a aplicação falha no startup se ``APP_API_KEY``
não for informada. O arquivo ``.env.example`` contém apenas valores falsos.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração imutável da aplicação, carregada do ambiente."""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["local", "test", "production"] = "local"
    app_version: str = "1.0.0"
    database_url: str = "sqlite+pysqlite:///./pipeline_demo.db"
    api_key: SecretStr = Field(min_length=16)
    previous_api_key: SecretStr | None = None
    api_key_scopes: str = "shipping:quote"
    rate_limit_per_minute: int = Field(default=60, ge=1, le=10_000)
    max_body_bytes: int = Field(default=16_384, ge=1024, le=1_048_576)
    auto_migrate: bool = False
    log_level: str = "INFO"

    def scopes(self) -> frozenset[str]:
        """Escopos do cliente autenticado, separados por vírgula."""

        return frozenset(item.strip() for item in self.api_key_scopes.split(",") if item.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Carrega e memoiza a configuração do processo."""

    return Settings.model_validate({})
