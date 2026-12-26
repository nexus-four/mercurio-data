import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import partial

from cytoolz import pipe
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient

from application.port.outbound.loader import LoaderPort
from shared.util.transformer import ChunkTransformer, SchemaTransformer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class QdrantLoadParams:
    collection_name: str
    record_schema_file: str | None = None


class QdrantLoader(
    LoaderPort[Mapping[str, object], QdrantLoadParams]
):
    def __init__(
        self,
        qdrant_client: QdrantClient,
        embedding_model: Embeddings,
        *,
        page_content_field: str = "text",
        metadata_fields: Sequence[str] | None = None,
        skip_empty_page_content: bool = False,
    ) -> None:
        if not page_content_field.strip():
            raise ValueError("page_content_field must not be empty")
        if not isinstance(skip_empty_page_content, bool):
            raise TypeError("skip_empty_page_content must be a boolean")

        selected_metadata_fields = (
            tuple(metadata_fields) if metadata_fields is not None else None
        )
        if selected_metadata_fields is not None:
            if any(not field.strip() for field in selected_metadata_fields):
                raise ValueError("metadata field names must not be empty")
            if page_content_field in selected_metadata_fields:
                raise ValueError(
                    "page_content_field cannot also be a metadata field"
                )

        self._qdrant_client = qdrant_client
        self._embedding_model = embedding_model
        self._page_content_field = page_content_field
        self._metadata_fields = selected_metadata_fields
        self._skip_empty_page_content = skip_empty_page_content
        self._is_open = False
        self._schema_transformer = SchemaTransformer()

    def open(self) -> None:
        if self._is_open:
            raise RuntimeError("Qdrant loader is already open")
        self._is_open = True

    def load(
        self,
        params: QdrantLoadParams,
        records: Sequence[Mapping[str, object]],
    ) -> None:
        if not self._is_open:
            raise RuntimeError("Qdrant loader is not open")
        if not records:
            return

        collection_name = params.collection_name.strip()
        if not collection_name:
            raise ValueError("collection_name must not be empty")

        transformed_records = pipe(
            records,
            partial(
                self._schema_transformer,
                schema_file=params.record_schema_file,
            ),
        )
        if self._skip_empty_page_content:
            records_with_content = [
                record
                for record in transformed_records
                if self._has_page_content(record)
            ]
            skipped_count = len(transformed_records) - len(records_with_content)
            if skipped_count:
                logger.info(
                    "Skipped %d record(s) with empty '%s' page content",
                    skipped_count,
                    self._page_content_field,
                )
            transformed_records = records_with_content
        transformed_records = ChunkTransformer(
            page_content_field=self._page_content_field,
        )(transformed_records)

        documents: list[Document] = []
        for record_number, record in enumerate(transformed_records, start=1):
            page_content = record.get(self._page_content_field)
            if not isinstance(page_content, str):
                raise TypeError(
                    f"record {record_number} field "
                    f"'{self._page_content_field}' must be a string"
                )
            if not page_content.strip():
                raise ValueError(
                    f"record {record_number} field "
                    f"'{self._page_content_field}' must not be empty"
                )

            if self._metadata_fields is None:
                metadata = {
                    key: value
                    for key, value in record.items()
                    if key != self._page_content_field
                }
            else:
                metadata = {
                    key: record[key]
                    for key in self._metadata_fields
                    if key in record
                }

            documents.append(
                Document(page_content=page_content, metadata=metadata)
            )

        if not self._qdrant_client.collection_exists(collection_name):
            raise ValueError(
                f"Qdrant collection '{collection_name}' does not exist"
            )

        vector_store = QdrantVectorStore(
            client=self._qdrant_client,
            collection_name=collection_name,
            embedding=self._embedding_model,
            validate_collection_config=False,
        )
        if documents:
            vector_store.add_documents(documents)

    def _has_page_content(self, record: Mapping[str, object]) -> bool:
        page_content = record.get(self._page_content_field)
        if page_content is None or page_content == "":
            return False
        return not (
            isinstance(page_content, str)
            and not page_content.strip()
        )

    def close(self) -> None:
        self._is_open = False
