from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial

import sqlalchemy as sa
from cytoolz import pipe
from sqlalchemy.engine import Engine
from sqlalchemy.exc import NoSuchTableError

from application.port.outbound.loader import LoaderPort
from shared.util.transformer import SchemaTransformer


@dataclass(frozen=True)
class PostgresLoadParams:
    table_name: str
    schema: str | None = None
    record_schema_file: str | None = None


class PostgresLoader(LoaderPort[Mapping[str, object], PostgresLoadParams]):
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._connection: sa.Connection | None = None
        self._transaction: sa.Transaction | None = None
        self._schema_transformer = SchemaTransformer()

    def open(self) -> None:
        if self._connection is not None:
            raise RuntimeError("Postgres loader is already open")

        self._connection = self._engine.connect()
        self._transaction = self._connection.begin()

    def load(
        self,
        params: PostgresLoadParams,
        records: Sequence[Mapping[str, object]],
    ) -> None:
        if self._connection is None:
            raise RuntimeError("Postgres loader is not open")
        if not records:
            return

        table_name = params.table_name.strip()
        if not table_name:
            raise ValueError("table_name must not be empty")

        schema = params.schema.strip() if params.schema is not None else None
        if schema == "":
            raise ValueError("schema must not be empty")

        transformed_records = pipe(
            records,
            partial(
                self._schema_transformer,
                schema_file=params.record_schema_file,
            ),
        )

        try:
            table = sa.Table(
                table_name,
                sa.MetaData(),
                autoload_with=self._connection,
                schema=schema,
            )
        except NoSuchTableError as error:
            qualified_name = f"{schema}.{table_name}" if schema else table_name
            raise ValueError(
                f"Postgres table '{qualified_name}' does not exist"
            ) from error

        column_names = set(table.c.keys())
        for record_number, record in enumerate(transformed_records, start=1):
            unknown_columns = set(record) - column_names
            if unknown_columns:
                names = ", ".join(sorted(unknown_columns))
                raise ValueError(
                    f"record {record_number} has unknown columns: {names}"
                )

        self._connection.execute(sa.insert(table), transformed_records)

    def close(self) -> None:
        if self._connection is None:
            return

        try:
            if self._transaction is not None:
                self._transaction.commit()
        finally:
            self._connection.close()
            self._connection = None
            self._transaction = None
