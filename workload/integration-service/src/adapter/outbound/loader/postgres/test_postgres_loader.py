import json
from collections.abc import Iterator

import pytest
import sqlalchemy as sa
from adapter.outbound.loader.postgres.loader import PostgresLoader, PostgresLoadParams
from sqlalchemy.engine import Engine


@pytest.fixture
def engine() -> Iterator[Engine]:
    engine = sa.create_engine("sqlite+pysqlite:///:memory:")
    metadata = sa.MetaData()
    sa.Table(
        "customers",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("category", sa.String),
    )
    metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def test_load_inserts_records(engine: Engine) -> None:
    loader = PostgresLoader(engine)
    loader.open()

    loader.load(
        PostgresLoadParams(table_name="customers"),
        [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Grace"}],
    )
    loader.close()

    with engine.connect() as connection:
        rows = connection.execute(
            sa.text("SELECT id, name FROM customers ORDER BY id")
        ).all()

    assert rows == [(1, "Ada"), (2, "Grace")]


def test_load_applies_schema_defaults(
    engine: Engine,
    tmp_path,
) -> None:
    schema_file = tmp_path / "customer.json"
    schema_file.write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "name": {"type": "string"},
                    "category": {"type": "string", "default": "general"},
                },
                "required": ["id", "name", "category"],
                "additionalProperties": False,
            }
        )
    )
    loader = PostgresLoader(engine)
    loader.open()

    loader.load(
        PostgresLoadParams(
            table_name="customers",
            record_schema_file=str(schema_file),
        ),
        [{"id": 1, "name": "Ada"}],
    )
    loader.close()

    with engine.connect() as connection:
        category = connection.execute(
            sa.text("SELECT category FROM customers WHERE id = 1")
        ).scalar_one()

    assert category == "general"


def test_load_requires_open_loader(engine: Engine) -> None:
    loader = PostgresLoader(engine)

    with pytest.raises(RuntimeError, match="not open"):
        loader.load(PostgresLoadParams(table_name="customers"), [{"id": 1}])


def test_load_rejects_empty_table_name(engine: Engine) -> None:
    loader = PostgresLoader(engine)
    loader.open()

    with pytest.raises(ValueError, match="table_name must not be empty"):
        loader.load(PostgresLoadParams(table_name=" "), [{"id": 1}])

    loader.close()


def test_load_rejects_unknown_table(engine: Engine) -> None:
    loader = PostgresLoader(engine)
    loader.open()

    with pytest.raises(ValueError, match="does not exist"):
        loader.load(PostgresLoadParams(table_name="missing"), [{"id": 1}])

    loader.close()


def test_load_rejects_unknown_columns(engine: Engine) -> None:
    loader = PostgresLoader(engine)
    loader.open()

    with pytest.raises(ValueError, match="unknown columns: email"):
        loader.load(
            PostgresLoadParams(table_name="customers"),
            [{"id": 1, "name": "Ada", "email": "ada@example.com"}],
        )

    loader.close()


def test_load_accepts_empty_records(engine: Engine) -> None:
    loader = PostgresLoader(engine)
    loader.open()
    loader.load(PostgresLoadParams(table_name="missing"), [])
    loader.close()
