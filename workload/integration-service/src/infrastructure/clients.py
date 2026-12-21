import os
from collections.abc import Iterator

from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient
from sqlalchemy import Engine, create_engine

_DEFAULT_QDRANT_URL = "http://qdrant-router:6333"
_DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
_DEFAULT_OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"


def create_qdrant_client() -> Iterator[QdrantClient]:
    client = QdrantClient(
        url=os.getenv("QDRANT_URL", _DEFAULT_QDRANT_URL),
        api_key=os.getenv("QDRANT_API_KEY") or None,
    )
    try:
        yield client
    finally:
        client.close()


def create_openai_embeddings() -> OpenAIEmbeddings:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY must be configured")

    model = os.getenv(
        "OPENAI_EMBEDDING_MODEL",
        _DEFAULT_OPENAI_EMBEDDING_MODEL,
    ).strip()
    if not model:
        raise ValueError("OPENAI_EMBEDDING_MODEL must not be empty")

    base_url = os.getenv("OPENAI_BASE_URL", _DEFAULT_OPENAI_BASE_URL).strip()
    if not base_url:
        raise ValueError("OPENAI_BASE_URL must not be empty")

    return OpenAIEmbeddings(
        model=model,
        api_key=api_key,
        base_url=base_url,
    )


def create_postgres_engine() -> Iterator[Engine]:
    database_url = (
        os.getenv("PRIMARY_POSTGRES_DATABASE_SQL_URL")
        or os.getenv("POSTGRES_DATABASE_SQL_URL")
        or ""
    ).strip()
    if not database_url:
        raise RuntimeError(
            "PRIMARY_POSTGRES_DATABASE_SQL_URL or "
            "POSTGRES_DATABASE_SQL_URL must be configured"
        )

    if database_url.startswith("postgres://"):
        database_url = database_url.replace(
            "postgres://",
            "postgresql+psycopg://",
            1,
        )
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://",
            "postgresql+psycopg://",
            1,
        )

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        engine.dispose()
