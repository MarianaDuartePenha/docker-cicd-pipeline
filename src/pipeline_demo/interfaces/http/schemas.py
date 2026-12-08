"""Schemas de entrada e saída com validação estrita."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pipeline_demo.domain.shipping import ServiceLevel


class QuoteRequestModel(BaseModel):
    """Entrada do endpoint de cotação; campos desconhecidos são rejeitados."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    zone_code: str = Field(min_length=2, max_length=16, pattern=r"^[A-Za-z0-9_-]+$")
    weight_g: int = Field(gt=0, le=50_000)
    distance_km: int = Field(gt=0, le=5_000)
    service_level: ServiceLevel = ServiceLevel.STANDARD


class QuoteResponseModel(BaseModel):
    """Cotação detalhada, em centavos."""

    model_config = ConfigDict(extra="forbid")

    zone_code: str
    service_level: str
    currency: Literal["BRL"] = "BRL"
    base_fee_cents: int
    weight_fee_cents: int
    distance_fee_cents: int
    express_surcharge_cents: int
    total_cents: int


class HealthResponseModel(BaseModel):
    status: Literal["ok"]
    version: str
    checks: dict[str, str]


class ProblemDetailModel(BaseModel):
    """Formato de erro documentado no OpenAPI."""

    type: str
    title: str
    status: int
    detail: str
    instance: str
    request_id: str
