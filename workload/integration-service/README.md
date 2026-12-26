# Integration Service

Python 3.13 workload managed with `uv`.

## Architecture

The package follows hexagonal boundaries:

- `domain/` holds domain models and business rules.
- `application/use_case/` holds orchestration.
- `application/port/` defines interfaces required by use cases.
- `adapter/inbound/` contains external entry points such as the CLI.
- `adapter/outbound/` contains integrations implementing application ports.
- The application package lives under `src/`.

### Ingestion use case

`BatchIngestionUseCase` orchestrates an extractor and loader with a
prepare/execute/cleanup lifecycle. It streams extracted records through
configurable batches and works with both the Qdrant and PostgreSQL adapters.

```python
from application.use_case.batch_ingestion import BatchIngestionUseCase

ingestion = BatchIngestionUseCase(
    extractor,
    extractor_params,
    loader,
    loader_params,
    batch_size=100,
)

ingestion.prepare()
try:
    ingestion.execute()
finally:
    ingestion.cleanup()
```

Inbound application ports distinguish execution lifecycles:

- `BatchPipelinePort.run` completes one finite run and returns extraction,
  transformation, and load counts.
- `StreamingPipelinePort.run` processes continuously until its `stop_event` is
  set, then returns counts for that run.

Both require a caller-provided `run_id` for correlating logs and results. Port
implementations should propagate stage failures instead of returning a
success-shaped result. The streaming adapter must observe the stop event and
stop its source cleanly. Source-specific checkpointing and retry/idempotency
policies must be defined by concrete adapters before relying on replay safety.

### Google Sheets API extractor

`GoogleSheetsExtractor` calls the Google Sheets REST API using
`google-auth`'s `AuthorizedSession`, which is built on Requests and handles
OAuth token application and refresh. It uses Google Application Default
Credentials for read-only access. Locally, point
`GOOGLE_APPLICATION_CREDENTIALS` at a service-account credentials file outside
the repository and share the spreadsheet with that service account. In Google
Cloud, use the workload's attached identity. Do not commit credentials.

Each `extract` call receives its own `GoogleSheetsRequest`. The first sheet row
is treated as unique, non-empty column headers; each subsequent non-empty row
is yielded as a `dict`. Missing trailing cells are filled with `None`. The
shared `ExtractorPort` remains source-agnostic. The adapter parses responses
with `orjson`, retries transient `429` and `5xx` responses, and requests dates
as formatted strings rather than Sheets serial numbers.

```python
from adapter.outbound.extractor.google_sheets.extractor import (
    GoogleSheetsExtractor,
    GoogleSheetsRequest,
)

extractor = GoogleSheetsExtractor()
try:
    extractor.open()
    for row in extractor.extract(
        GoogleSheetsRequest(
            spreadsheet_id="spreadsheet-id",
            range_name="Customers!A:C",
        )
    ):
        print(row)
finally:
    extractor.close()
```

### Public Google Sheets extractor

For a sheet shared for public viewing, use
`extract.type: google-sheets-public`. `GoogleSheetsExtractor(auth_mode="public")`
reads the public Google Visualization endpoint without Google credentials and
preserves native cell value types. It requires `spreadsheet_id` and `sheet_id`;
custom `range_name` values are not supported. The `google-sheets` type uses
`GoogleSheetsExtractor(auth_mode="adc")` for private sheets.

### Qdrant loader

`QdrantLoader` accepts an already-configured Qdrant client and maps
each record's `text` field to `Document.page_content`. By default all other
fields become document metadata. Set `page_content_field` and
`metadata_fields` to select a different content key and any subset of metadata
keys.

Dishka's application-scoped provider creates the shared Qdrant client and
OpenAI embeddings from the service environment, then injects both into the
loader. Choose the Qdrant collection for each load with
`QdrantLoadParams`. Configure `QDRANT_URL`, optional
`QDRANT_API_KEY`, `OPENAI_API_KEY`, and optionally `OPENAI_EMBEDDING_MODEL`.
Set `OPENAI_BASE_URL` to use a custom OpenAI-compatible endpoint; it defaults
to `https://api.openai.com/v1`.
The selected Qdrant collection must already exist and have vector dimensions
compatible with the configured embedding model.

```python
from adapter.outbound.loader.qdrant.loader import (
    QdrantLoadParams,
    QdrantLoader,
)

loader = await container.get(QdrantLoader)
params = QdrantLoadParams(
    collection_name="customer-records",
)
try:
    loader.open()
    loader.load(params, records)
finally:
    loader.close()
```

### PostgreSQL loader

`PostgresLoader` uses SQLAlchemy to insert mappings into an existing PostgreSQL
table. It reflects the table schema and validates each record's keys before
executing a bulk insert. When `record_schema_file` is set in loader params,
records are schema-validated and declared defaults are applied first. Configure
`PRIMARY_POSTGRES_DATABASE_SQL_URL`, or `POSTGRES_DATABASE_SQL_URL` as a
fallback.

```python
from adapter.outbound.loader.postgres.loader import (
    PostgresLoadParams,
    PostgresLoader,
)

loader = await container.get(PostgresLoader)
params = PostgresLoadParams(
    table_name="customer_records",
    schema="public",
)
try:
    loader.open()
    loader.load(params, records)
finally:
    loader.close()
```

## CLI ingestion

Run the workload as an ingestion command. The params YAML file selects the
source and destination using `extract.type: google-sheets` or
`extract.type: google-sheets-public`, and either
`load.type: qdrant` or `load.type: postgres`. Each section also supplies its
adapter parameters. The `extract` section accepts `spreadsheet_id` and optional `sheet_id` or
`range_name`. Without a `sheet_id` or range, the first sheet's `A:ZZ` range is
used. The `load` section selects Qdrant with `collection_name`, or PostgreSQL
with `table_name` and optional `table_schema`. For Qdrant, `page_content_field`
and `metadata_fields` can also be set under `load`. Both loaders accept an
optional `record_schema_file`; schema validation runs before destination
loading, declared JSON Schema defaults are applied, and values are not
type-coerced. PostgreSQL uses only this schema transformer. Qdrant additionally
applies the schema transformer followed by LangChain's recursive character
splitter, preserving metadata on each text chunk. Chunk size (1000) and overlap
(200) are set in code by `ChunkTransformer`, not in params files.

PostgreSQL ingestion params for the example Olist sheets are provided in
`params/google-sheets-public-customers-to-postgres.yaml`,
`params/google-sheets-public-geolocation-to-postgres.yaml`,
`params/google-sheets-public-order-reviews-to-postgres.yaml`, and
`params/google-sheets-public-sellers-to-postgres.yaml`.
Run any of them by passing its path to `--params-file`, for example:

```bash
uv run mercurio batch ingest \
  --params-file params/google-sheets-public-customers-to-postgres.yaml \
  --env-file .env
```

For Qdrant, `params/google-sheets-public-order-reviews-to-qdrant.yaml`
indexes review comments and keeps the review fields as metadata. It enables
`skip_empty_page_content` to skip reviews with blank or null comments; skipped
record counts are logged. The `order_reviews` Qdrant collection must exist
before running this ingestion.

Pass the environment file separately if needed. If omitted, the CLI uses
environment variables already provided by the container or server. When an env
file is provided, existing process environment variables take precedence.

```bash
uv run mercurio batch ingest \
  --params-file params/google-sheets-public-to-postgres.yaml \
  --env-file .env \
  --batch-size 250
```

Use `params/google-sheets-public-to-qdrant.yaml` for the Qdrant destination example.
PostgreSQL connection settings use `PRIMARY_POSTGRES_DATABASE_SQL_URL`, with
`POSTGRES_DATABASE_SQL_URL` as a fallback. Qdrant uses `QDRANT_URL`,
`QDRANT_API_KEY`, and OpenAI embedding environment settings, including
`OPENAI_BASE_URL`. The public Sheets
extractor does not require Google credentials; the authenticated `google-sheets`
extractor uses Application Default Credentials.

## Local development

From this directory:

```bash
uv sync --group dev
uv run pytest
uv run ruff check src
uv run mercurio --help
uv run mercurio batch ingest --help
```

The repository root Makefile can build and run the container with:

```bash
make setup-env ENV=dev
make start ENV=dev
```
