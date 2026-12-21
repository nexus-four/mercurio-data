from collections.abc import Mapping, Sequence

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


class ChunkTransformer:
    def __init__(
        self,
        *,
        page_content_field: str = "text",
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
    ) -> None:
        if not page_content_field.strip():
            raise ValueError("page_content_field must not be empty")
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than zero")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError(
                "chunk_overlap must be non-negative and less than chunk_size"
            )

        self._page_content_field = page_content_field
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def __call__(
        self,
        records: Sequence[Mapping[str, object]],
    ) -> list[dict[str, object]]:
        documents: list[Document] = []
        for record_number, record in enumerate(records, start=1):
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
            metadata = {
                key: value
                for key, value in record.items()
                if key != self._page_content_field
            }
            documents.append(
                Document(page_content=page_content, metadata=metadata)
            )

        chunks = self._splitter.split_documents(documents)
        return [
            {
                **chunk.metadata,
                self._page_content_field: chunk.page_content,
            }
            for chunk in chunks
        ]
