import json

import pytest

from shared.util.transformer.schema import SchemaTransformer


def test_schema_transformer_applies_defaults_without_mutating_input(
    tmp_path,
) -> None:
    schema_file = tmp_path / "record.json"
    schema_file.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "status": {"type": "string", "default": "new"},
                },
                "required": ["name", "status"],
                "additionalProperties": False,
            }
        )
    )
    transformer = SchemaTransformer()
    source = {"name": "item"}

    transformed = transformer([source], schema_file=str(schema_file))

    assert transformed == [{"name": "item", "status": "new"}]
    assert source == {"name": "item"}
    assert transformer([{"name": "another"}], schema_file=str(schema_file)) == [
        {"name": "another", "status": "new"}
    ]


def test_schema_transformer_rejects_records_outside_schema(tmp_path) -> None:
    schema_file = tmp_path / "record.json"
    schema_file.write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
                "additionalProperties": False,
            }
        )
    )

    with pytest.raises(ValueError, match="record 1.*name"):
        SchemaTransformer()(
            [{"unexpected": "field"}],
            schema_file=str(schema_file),
        )


def test_schema_transformer_copies_records_without_schema() -> None:
    source = {"name": "item"}

    transformed = SchemaTransformer()([source], schema_file=None)

    assert transformed == [source]
    assert transformed[0] is not source
