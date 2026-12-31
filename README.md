# 🧱 Mercurio Data

Mercurio Data is a data-ingestion repository. Its current workload, the
Python-based `integration-service`, imports Olist e-commerce data from Google
Sheets into PostgreSQL or Qdrant.

The repository includes PostgreSQL and Qdrant for local development, JSON
Schemas and a PostgreSQL DDL for the Olist tables, and CLI parameter files for
the available ingestion jobs. The current data model is documented in the
[Olist ERD](docs/olist_erd.drawio).

## 🔄 Data Flow

```text
Public or private Google Sheets
             |
             v
      Mercurio CLI
        /       \
       v         v
 PostgreSQL    Qdrant
```

The service validates records against JSON Schema before loading them.
PostgreSQL tables and Qdrant collections must already exist; ingestion does
not create either destination automatically.

## 🗂️ Repository Layout

```text
.
├── docs/                 Olist data-model diagram
├── infrastructure/       Local PostgreSQL, Qdrant, and optional dependencies
├── script/               Environment setup and Git hooks
├── workload/
│   └── integration-service/  Google Sheets ingestion CLI
├── .github/workflows/    Validation and release automation
├── stack.mk              Local infrastructure/workload selections
└── Makefile              Repository lifecycle commands
```

See the [workload guide](workload/README.md), the
[integration-service guide](workload/integration-service/README.md), and the
[infrastructure guide](infrastructure/README.md) for details.

## 🚀 Local Setup

Requirements: Docker with Compose, `make`, Python 3.13, and `uv`.

1. Generate the local infrastructure environment files:

   ```bash
   make setup-env ENV=dev
   ```

   Review and configure the generated files before starting services.

2. Start the selected local dependencies:

   ```bash
   make start ENV=dev
   ```

   The current [stack selections](stack.mk) start PostgreSQL and Qdrant. The
   `WORKLOAD` selection is empty, so `make start` does not launch the
   integration service; run ingestion through its CLI as shown below.

3. Apply the Olist DDL to the PostgreSQL primary before loading data. The
   migration is at
   [olist_ddl.sql](workload/integration-service/migration/olist_ddl.sql);
   table creation is not part of `make start`.

4. Configure the service's PostgreSQL connection and run an ingestion job:

   ```bash
   cp workload/integration-service/env/google-sheets-public-to-postgres.env.example \
     workload/integration-service/env/google-sheets-public-to-postgres.env
   # Set POSTGRES_DATABASE_SQL_URL in the copied file.

   cd workload/integration-service
   uv sync --group dev
   uv run mercurio batch ingest \
     --params-file params/google-sheets-public-customers-to-postgres.yaml \
     --env-file env/google-sheets-public-to-postgres.env
   ```

   The Olist sheets are public and do not require Google credentials. Private
   Sheets can use Application Default Credentials instead.

The PostgreSQL loader inserts rows into existing tables; it does not upsert or
truncate. Avoid rerunning an ingestion against populated tables unless
duplicates are handled intentionally. `make stop ENV=dev` stops services but
preserves their Docker volumes.

## 🧪 Validation

From `workload/integration-service`:

```bash
uv run pytest
uv run ruff check src
uv run mercurio --help
```

## 📚 Other Repository Guides

- [Infrastructure](infrastructure/README.md)
- [Repository scripts](script/README.md)
- [GitHub Actions](.github/workflows/README.md)

## 🤝 Contributing

Keep ingestion configurations, schemas, and database definitions aligned.
Run the relevant tests and linters before submitting changes. Do not commit
credentials or generated environment files.
