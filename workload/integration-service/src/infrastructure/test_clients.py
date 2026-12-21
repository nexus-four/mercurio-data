from collections.abc import Iterator

import pytest
from infrastructure.clients import create_postgres_engine
from sqlalchemy.engine import Engine


@pytest.mark.parametrize(
    "database_url",
    [
        "postgres://user:password@localhost:5432/database",
        "postgresql://user:password@localhost:5432/database",
        "postgresql+psycopg://user:password@localhost:5432/database",
    ],
)
def test_postgres_engine_uses_psycopg_driver(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    monkeypatch.delenv("PRIMARY_POSTGRES_DATABASE_SQL_URL", raising=False)
    monkeypatch.setenv("POSTGRES_DATABASE_SQL_URL", database_url)

    engine_generator: Iterator[Engine] = create_postgres_engine()
    engine = next(engine_generator)
    try:
        assert engine.url.drivername == "postgresql+psycopg"
    finally:
        engine_generator.close()
