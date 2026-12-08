"""CLI de migração usado pelo serviço ``migrate`` do docker compose."""

import json

from pipeline_demo.config import get_settings
from pipeline_demo.infrastructure.db import build_engine, run_migrations


def main() -> int:
    settings = get_settings()
    engine = build_engine(settings.database_url)
    try:
        applied = run_migrations(engine)
    finally:
        engine.dispose()
    print(json.dumps({"applied": applied}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
