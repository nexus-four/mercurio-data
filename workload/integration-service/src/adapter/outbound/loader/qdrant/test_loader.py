import json
from collections.abc import Iterator
from typing import Any, Self

import pytest
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import VectorStore
from qdrant_client import QdrantClient, models

from adapter.outbound.loader.qdrant import loader as qdrant_loader
from adapter.outbound.loader.qdrant.loader import (
    QdrantLoader,
    QdrantLoadParams,
)


class FakeVectorStore(VectorStore):
    def __init__(self) -> None:
        self.added_documents: list[Document] = []

    def add_documents(
        self,
        documents: list[Document],
        **kwargs: Any,
    ) -> list[str]:
        self.added_documents.extend(documents)
        return []

    def similarity_search(
        self,
        query: str,
        k: int = 4,
        **kwargs: Any,
    ) -> list[Document]:
        return []

    @classmethod
    def from_texts(
        cls,
        texts: list[str],
        embedding: Embeddings,
        metadatas: list[dict[str, Any]] | None = None,
        *,
        ids: list[str] | None = None,
        **kwargs: Any,
    ) -> Self:
        raise NotImplementedError


class FakeEmbeddings(Embeddings):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [0.0]


@pytest.fixture
def qdrant_client() -> Iterator[QdrantClient]:
    client = QdrantClient(":memory:")
    client.create_collection(
        collection_name="test-collection",
        vectors_config=models.VectorParams(
            size=1,
            distance=models.Distance.COSINE,
        ),
    )
    try:
        yield client
    finally:
        client.close()


def create_loader(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
    vector_store: FakeVectorStore,
    *,
    embedding_model: Embeddings | None = None,
    page_content_field: str = "text",
    metadata_fields: list[str] | None = None,
    skip_empty_page_content: bool = False,
) -> tuple[QdrantLoader, dict[str, object]]:
    vector_store_args: dict[str, object] = {}
    selected_embedding_model = (
        embedding_model if embedding_model is not None else FakeEmbeddings()
    )

    def make_vector_store(**kwargs: object) -> FakeVectorStore:
        vector_store_args.update(kwargs)
        return vector_store

    monkeypatch.setattr(
        qdrant_loader,
        "QdrantVectorStore",
        make_vector_store,
    )
    loader = QdrantLoader(
        qdrant_client,
        selected_embedding_model,
        page_content_field=page_content_field,
        metadata_fields=metadata_fields,
        skip_empty_page_content=skip_empty_page_content,
    )
    return loader, vector_store_args


def test_load_uses_collection_param_and_injected_embedding_model(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
) -> None:
    vector_store = FakeVectorStore()
    embedding_model = FakeEmbeddings()
    loader, vector_store_args = create_loader(
        monkeypatch,
        qdrant_client,
        vector_store,
        embedding_model=embedding_model,
    )
    loader.open()

    loader.load(
        QdrantLoadParams(
            collection_name="test-collection",
        ),
        [{"text": "A document"}],
    )

    assert vector_store_args["collection_name"] == "test-collection"
    assert vector_store_args["embedding"] is embedding_model
    assert vector_store.added_documents == [
        Document(page_content="A document", metadata={})
    ]


def test_loads_records_with_selected_metadata(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
) -> None:
    vector_store = FakeVectorStore()
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        vector_store,
        page_content_field="description",
        metadata_fields=["id", "category"],
    )
    loader.open()

    loader.load(
        QdrantLoadParams(
            collection_name="test-collection",
        ),
        [
            {
                "id": "item-1",
                "description": "First item",
                "category": "books",
                "unused": "ignore",
            },
            {
                "id": "item-2",
                "description": "Second item",
                "unused": "ignore",
            },
        ],
    )

    assert vector_store.added_documents == [
        Document(
            page_content="First item",
            metadata={"id": "item-1", "category": "books"},
        ),
        Document(page_content="Second item", metadata={"id": "item-2"}),
    ]


def test_skips_records_with_empty_page_content_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO")
    vector_store = FakeVectorStore()
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        vector_store,
        page_content_field="review_comment_message",
        skip_empty_page_content=True,
    )
    loader.open()

    loader.load(
        QdrantLoadParams(collection_name="test-collection"),
        [
            {"review_id": "review-1", "review_comment_message": None},
            {"review_id": "review-2", "review_comment_message": "  "},
            {"review_id": "review-3", "review_comment_message": "Good product"},
        ],
    )

    assert vector_store.added_documents == [
        Document(
            page_content="Good product",
            metadata={"review_id": "review-3"},
        )
    ]
    assert "Skipped 2 record(s)" in caplog.text


def test_defaults_metadata_to_all_fields_except_text(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
) -> None:
    vector_store = FakeVectorStore()
    loader, _ = create_loader(monkeypatch, qdrant_client, vector_store)
    loader.open()

    loader.load(
        QdrantLoadParams(
            collection_name="test-collection",
        ),
        [{"text": "A document", "source": "sheet", "row": 4}],
    )

    assert vector_store.added_documents == [
        Document(
            page_content="A document",
            metadata={"source": "sheet", "row": 4},
        )
    ]


def test_load_applies_schema_then_chunks_documents(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
    tmp_path,
) -> None:
    schema_file = tmp_path / "record.json"
    schema_file.write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "category": {"type": "string", "default": "general"},
                },
                "required": ["text", "category"],
                "additionalProperties": False,
            }
        )
    )
    vector_store = FakeVectorStore()
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        vector_store,
    )
    loader.open()

    loader.load(
        QdrantLoadParams(
            collection_name="test-collection",
            record_schema_file=str(schema_file),
        ),
        [{"text": "a" * 1201}],
    )
    loader.close()

    assert len(vector_store.added_documents) > 1
    assert all(
        len(document.page_content) <= 1000
        for document in vector_store.added_documents
    )
    assert all(
        document.metadata == {"category": "general"}
        for document in vector_store.added_documents
    )


def test_load_requires_open_loader(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
) -> None:
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        FakeVectorStore(),
    )

    with pytest.raises(RuntimeError, match="not open"):
        loader.load(
            QdrantLoadParams(
                collection_name="test-collection",
            ),
            [{"text": "A document"}],
        )


@pytest.mark.parametrize(
    ("record", "exception", "message"),
    [
        ({"text": 1}, TypeError, "must be a string"),
        ({"text": "  "}, ValueError, "must not be empty"),
    ],
)
def test_rejects_invalid_page_content_field(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
    record: dict[str, object],
    exception: type[Exception],
    message: str,
) -> None:
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        FakeVectorStore(),
    )
    loader.open()

    with pytest.raises(exception, match=message):
        loader.load(
            QdrantLoadParams(
                collection_name="test-collection",
            ),
            [record],
        )


def test_rejects_page_content_field_as_metadata(
    qdrant_client: QdrantClient,
) -> None:
    with pytest.raises(ValueError, match="cannot also be a metadata field"):
        QdrantLoader(
            qdrant_client,
            lambda _: FakeEmbeddings(),
            page_content_field="text",
            metadata_fields=["text"],
        )


@pytest.mark.parametrize(
    ("collection_name", "message"),
    [
        (" ", "collection_name must not be empty"),
    ],
)
def test_rejects_empty_load_params(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
    collection_name: str,
    message: str,
) -> None:
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        FakeVectorStore(),
    )
    loader.open()

    with pytest.raises(ValueError, match=message):
        loader.load(
            QdrantLoadParams(
                collection_name=collection_name,
            ),
            [{"text": "A document"}],
        )


def test_rejects_unknown_collection(
    monkeypatch: pytest.MonkeyPatch,
    qdrant_client: QdrantClient,
) -> None:
    loader, _ = create_loader(
        monkeypatch,
        qdrant_client,
        FakeVectorStore(),
    )
    loader.open()

    with pytest.raises(ValueError, match="does not exist"):
        loader.load(
            QdrantLoadParams(
                collection_name="missing-collection",
            ),
            [{"text": "A document"}],
        )
