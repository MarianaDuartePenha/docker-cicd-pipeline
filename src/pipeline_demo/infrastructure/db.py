"""Engine, execução idempotente de migrations e repositório SQL."""

from importlib import resources

from sqlalchemy import Engine, create_engine, text

from pipeline_demo.domain.shipping import Money, ShippingZone, Weight


def build_engine(database_url: str) -> Engine:
    """Cria a engine; ``pool_pre_ping`` evita conexão morta após restart do banco."""

    return create_engine(database_url, pool_pre_ping=True, future=True)


def _scripts() -> list[tuple[str, str]]:
    root = resources.files("pipeline_demo.migrations")
    entries = sorted(
        (entry for entry in root.iterdir() if entry.name.endswith(".sql")),
        key=lambda entry: entry.name,
    )
    return [(entry.name, entry.read_text(encoding="utf-8")) for entry in entries]


def _split_statements(script: str) -> list[str]:
    return [statement.strip() for statement in script.split(";") if statement.strip()]


def run_migrations(engine: Engine) -> list[str]:
    """Aplica apenas migrations ainda não registradas e retorna os nomes aplicados.

    A tabela ``schema_migrations`` e cada script rodam na mesma transação: ou a
    versão inteira é aplicada, ou nada é registrado.
    """

    applied_now: list[str] = []
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, "
            "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        rows = connection.exec_driver_sql("SELECT version FROM schema_migrations").all()
        applied = {str(row[0]) for row in rows}

        for name, script in _scripts():
            if name in applied:
                continue
            for statement in _split_statements(script):
                connection.exec_driver_sql(statement)
            connection.execute(
                text("INSERT INTO schema_migrations (version) VALUES (:version)"),
                {"version": name},
            )
            applied_now.append(name)

    return applied_now


class SqlZoneRepository:
    """Implementação da porta ``ZoneRepository`` com SQL parametrizado."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get_by_code(self, code: str) -> ShippingZone | None:
        query = text(
            "SELECT code, name, base_fee_cents, per_kg_cents, per_km_cents, max_weight_g "
            "FROM shipping_zones WHERE code = :code"
        )
        with self._engine.connect() as connection:
            row = connection.execute(query, {"code": code}).mappings().first()

        if row is None:
            return None

        return ShippingZone(
            code=str(row["code"]),
            name=str(row["name"]),
            base_fee=Money(int(row["base_fee_cents"])),
            per_kg=Money(int(row["per_kg_cents"])),
            per_km=Money(int(row["per_km_cents"])),
            max_weight=Weight(int(row["max_weight_g"])),
        )

    def ping(self) -> None:
        with self._engine.connect() as connection:
            connection.execute(text("SELECT 1"))
