from shared.util.transformer.chunk import ChunkTransformer


def test_chunk_transformer_splits_text_and_preserves_metadata() -> None:
    transformer = ChunkTransformer(
        page_content_field="description",
        chunk_size=4,
        chunk_overlap=1,
    )

    chunks = transformer(
        [{"description": "abcdefgh", "product_id": "p-1"}]
    )

    assert len(chunks) > 1
    assert all(len(chunk["description"]) <= 4 for chunk in chunks)
    assert all(chunk["product_id"] == "p-1" for chunk in chunks)
