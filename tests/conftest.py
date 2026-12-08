"""Fixtures compartilhadas: banco efêmero, app e cliente HTTP."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.engine import URL

from pipeline_demo.config import Settings
from pipeline_demo.infrastructure.db import SqlZoneRepository, build_engine, run_migrations
from pipeline_demo.main import create_app

TEST_API_KEY = "test-key-0123456789abcdef"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env="test",
        api_key=SecretStr(TEST_API_KEY),
        rate_limit_per_minute=100,
        log_level="WARNING",
    )


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = URL.create("sqlite+pysqlite", database=str(tmp_path / "test.db"))
    engine = build_engine(str(url))
    run_migrations(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def repository(engine: Engine) -> SqlZoneRepository:
    return SqlZoneRepository(engine)


@pytest.fixture
def client(settings: Settings, repository: SqlZoneRepository) -> Iterator[TestClient]:
    app = create_app(settings=settings, zone_repository=repository)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"X-API-Key": TEST_API_KEY}
