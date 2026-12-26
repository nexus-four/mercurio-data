# 🧩 Workloads

`workload/` currently contains one application workload:
[integration-service](integration-service/README.md). It is a Python 3.13
CLI for ingesting Olist records from Google Sheets into PostgreSQL or Qdrant.

The root `stack.mk` currently leaves `WORKLOAD` empty. Therefore,
`make start ENV=dev` starts the selected infrastructure but does not run the
integration service. Run ingestion explicitly with the `mercurio` CLI.

## 📦 Integration Service

The service uses `uv` and follows ports-and-adapters boundaries. Its batch
pipeline:

1. Extracts rows from public Google Sheets or authenticated Google Sheets API.
2. Validates records and applies declared defaults using JSON Schema Draft
   2020-12.
3. Loads rows into an existing PostgreSQL table or text documents into an
   existing Qdrant collection.

The service does not create destination tables or collections. For PostgreSQL,
apply the Olist definitions in
[migration/olist_ddl.sql](integration-service/migration/olist_ddl.sql) first.
For Qdrant, create the collection with vector dimensions compatible with the
configured embedding model.

### 🗄️ PostgreSQL Parameter Files

The public Olist Sheets have PostgreSQL parameter files and corresponding
schemas in `integration-service/params/` and `integration-service/schema/`.
Run them in dependency order:

1. `google-sheets-public-customers-to-postgres.yaml`
2. `google-sheets-public-sellers-to-postgres.yaml`
3. `google-sheets-public-product-category-name-translation-to-postgres.yaml`
4. `google-sheets-public-products-to-postgres.yaml`
5. `google-sheets-public-orders-to-postgres.yaml`
6. `google-sheets-public-order-items-to-postgres.yaml`
7. `google-sheets-public-order-payments-to-postgres.yaml`
8. `google-sheets-public-order-reviews-to-postgres.yaml`
9. `google-sheets-public-geolocation-to-postgres.yaml`

The order satisfies the foreign-key dependencies in the DDL. For example,
from `workload/integration-service`:

```bash
uv run mercurio batch ingest \
  --params-file params/google-sheets-public-customers-to-postgres.yaml \
  --env-file env/google-sheets-public-to-postgres.env \
  --batch-size 5000
```

Set `POSTGRES_DATABASE_SQL_URL` in the environment file to connect to the
PostgreSQL primary. When using the repository's local Docker stack from the
host, PostgreSQL is published on `localhost:5433`.

The loader inserts into existing tables and does not upsert or clear rows.
These jobs are not idempotent; rerunning them against populated tables can
violate primary-key constraints.

### 🔎 Qdrant

`google-sheets-public-order-reviews-to-qdrant.yaml` indexes non-empty review
comments and stores review fields as metadata. Blank or null comments are
skipped and logged. The `order_reviews` collection must exist before the job
runs. Configure `QDRANT_URL`, `OPENAI_API_KEY`, and, if needed,
`OPENAI_BASE_URL` and `OPENAI_EMBEDDING_MODEL` in
`env/google-sheets-public-to-qdrant.env`.

For a host process, the local Qdrant router URL is `http://localhost:6339`.
Containers attached to the repository network should use
`http://qdrant-router:6333`.

## 🧪 Local Development

From `workload/integration-service`:

```bash
uv sync --group dev
uv run pytest
uv run ruff check src
uv run mercurio --help
uv run mercurio batch ingest --help
```

See the [integration-service guide](integration-service/README.md) for
extractor, loader, schema, and CLI details.
