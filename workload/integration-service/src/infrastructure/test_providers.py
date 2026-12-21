import asyncio
from collections.abc import Iterator

import pytest
from adapter.outbound.qdrant.loader import (
    QdrantLoader,
    QdrantLoadParams,
)
from dishka import Scope, make_async_container, provide
from infrastructure.clients import create_openai_embeddings
from infrastructure.providers import IntegrationProvider
from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient, models


class FakeEmbeddings(OpenAIEmbeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [0.1, 0.2]


class InMemoryIntegrationProvider(IntegrationProvider):
    @provide(scope=Scope.APP, override=True)
    def qdrant_client(self) -> Iterator[QdrantClient]:
        client = QdrantClient(":memory:")
        for collection_name in ("requested-collection", "other-collection"):
            client.create_collection(
                collection_name=collection_name,
                vectors_config=models.VectorParams(
                    size=2,
                    distance=models.Distance.COSINE,
                ),
            )
        try:
            yield client
        finally:
            client.close()

    @provide(scope=Scope.APP, override=True)
    def embeddings(self) -> OpenAIEmbeddings:
        return FakeEmbeddings(
            model="test-embedding-model",
            api_key="test-key",
        )


def test_dishka_load_uses_requested_collection() -> None:
    container = make_async_container(InMemoryIntegrationProvider())

    async def load_documents() -> tuple[int, int]:
        async with container:
            loader = await container.get(QdrantLoader)
            loader.open()
            loader.load(
                QdrantLoadParams(
                    collection_name="requested-collection",
                ),
                [{"text": "A document", "source": "test"}],
            )
            qdrant_client = await container.get(QdrantClient)
            requested_count = qdrant_client.count(
                collection_name="requested-collection",
                exact=True,
            ).count
            other_count = qdrant_client.count(
                collection_name="other-collection",
                exact=True,
            ).count
            loader.close()
            return requested_count, other_count

    assert asyncio.run(load_documents()) == (1, 0)


def test_openai_embeddings_use_configured_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "configured-test-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://openai-compatible.example/v1")

    embeddings = create_openai_embeddings()

    assert isinstance(embeddings, OpenAIEmbeddings)
    assert embeddings.model == "configured-test-model"
    assert embeddings.openai_api_base == "https://openai-compatible.example/v1"


def test_openai_embeddings_use_default_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)

    embeddings = create_openai_embeddings()

    assert embeddings.openai_api_base == "https://api.openai.com/v1"
