"""Testes de integração: migrations e repositório SQL parametrizado."""

import pytest
from sqlalchemy import Engine, text

from pipeline_demo.infrastructure.db import SqlZoneRepository, run_migrations

pytestmark = pytest.mark.integration


def test_migrations_are_idempotent(engine: Engine) -> None:
    assert run_migrations(engine) == []

    with engine.connect() as connection:
        versions = (
            connection.execute(text("SELECT version FROM schema_migrations ORDER BY version"))
            .scalars()
            .all()
        )

    assert list(versions) == ["001_schema.sql", "002_seed.sql"]


def test_seeded_zones_are_read_through_the_port(engine: Engine) -> None:
    repository = SqlZoneRepository(engine)

    zone = repository.get_by_code("SP-CAPITAL")

    assert zone is not None
    assert zone.name == "São Paulo - Capital"
    assert zone.base_fee.cents == 1290
    assert zone.per_kg.cents == 350
    assert zone.per_km.cents == 2
    assert zone.max_weight.grams == 30_000


def test_unknown_zone_returns_none(engine: Engine) -> None:
    assert SqlZoneRepository(engine).get_by_code("INEXISTENTE") is None


def test_sql_injection_attempt_is_treated_as_literal(engine: Engine) -> None:
    repository = SqlZoneRepository(engine)
    assert repository.get_by_code("' OR 1=1 --") is None


def test_ping_works(engine: Engine) -> None:
    SqlZoneRepository(engine).ping()
