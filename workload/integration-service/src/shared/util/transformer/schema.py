import copy
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError

type Record = Mapping[str, object]


class SchemaTransformer:
    def __init__(self) -> None:
        self._validators: dict[str, Draft202012Validator] = {}

    def __call__(
        self,
        records: Sequence[Record],
        *,
        schema_file: str | None,
    ) -> list[dict[str, object]]:
        if schema_file is None:
            return [dict(record) for record in records]

        validator = self._get_validator(schema_file)
        transformed_records: list[dict[str, object]] = []
        for record_number, record in enumerate(records, start=1):
            transformed = _apply_defaults(dict(record), validator.schema)
            try:
                validator.validate(transformed)
            except ValidationError as error:
                location = ".".join(str(part) for part in error.absolute_path)
                location = location or "<root>"
                raise ValueError(
                    f"record {record_number} does not match schema at "
                    f"'{location}': {error.message}"
                ) from error
            transformed_records.append(transformed)

        return transformed_records

    def _get_validator(self, schema_file: str) -> Draft202012Validator:
        if not schema_file.strip():
            raise ValueError("record_schema_file must not be empty")

        path = str(Path(schema_file))
        validator = self._validators.get(path)
        if validator is None:
            schema = json.loads(Path(path).read_text())
            if not isinstance(schema, Mapping):
                raise TypeError("JSON schema file must contain an object")
            Draft202012Validator.check_schema(schema)
            validator = Draft202012Validator(
                dict(schema),
                format_checker=Draft202012Validator.FORMAT_CHECKER,
            )
            self._validators[path] = validator
        return validator


def _apply_defaults(
    instance: object,
    schema: Mapping[str, object],
) -> object:
    if isinstance(instance, dict):
        transformed = dict(instance)
        properties = schema.get("properties")
        if isinstance(properties, dict):
            for name, property_schema in properties.items():
                if not isinstance(name, str) or not isinstance(
                    property_schema,
                    dict,
                ):
                    continue
                if name not in transformed and "default" in property_schema:
                    transformed[name] = copy.deepcopy(property_schema["default"])
                if name in transformed:
                    transformed[name] = _apply_defaults(
                        transformed[name],
                        property_schema,
                    )
        return transformed

    if isinstance(instance, list):
        items_schema = schema.get("items")
        if isinstance(items_schema, dict):
            return [_apply_defaults(item, items_schema) for item in instance]

    return instance
