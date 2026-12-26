import os
from collections.abc import Iterable, Sequence
from typing import Self

import pytest
from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient

from adapter.inbound.cli import app as cli
from adapter.outbound.extractor.google_sheets.extractor import GoogleSheetsRequest
from adapter.outbound.loader.qdrant.loader import QdrantLoadParams
from container.providers import IntegrationProvider


class FakeExtractor:
    def __init__(self) -> None:
        self.opened = False

    def open(self) -> None:
        self.opened = True

    def extract(
        self,
        params: GoogleSheetsRequest,
    ) -> Iterable[dict[str, object]]:
        assert self.opened
        assert params.spreadsheet_id == "sheet-id"
        assert params.range_name is None
        assert params.sheet_id == 42
        return iter([{"content": "row"}])

    def close(self) -> None:
        self.opened = False


class FakeLoader:
    def __init__(self) -> None:
        self.opened = False
        self.records: list[dict[str, object]] = []

    def open(self) -> None:
        self.opened = True

    def load(
        self,
        params: QdrantLoadParams,
        records: Sequence[dict[str, object]],
    ) -> None:
        assert self.opened
        assert params.collection_name == "documents"
        assert params.record_schema_file == "schema/products.json"
        self.records.extend(records)

    def close(self) -> None:
        self.opened = False


class FakeContainer:
    def __init__(self, client: object, embeddings: object) -> None:
        self.client = client
        self.embeddings = embeddings

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def get(self, dependency: type[object]) -> object:
        if dependency is QdrantClient:
            return self.client
        if dependency is OpenAIEmbeddings:
            return self.embeddings
        raise AssertionError(f"unexpected dependency: {dependency}")


@pytest.mark.parametrize("use_env_file", [True, False])
@pytest.mark.parametrize(
    "extractor_type",
    ["google-sheets", "google-sheets-public"],
)
def test_cli_uses_env_file_or_existing_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    use_env_file: bool,
    extractor_type: str,
) -> None:
    params_folder = tmp_path / "params"
    params_folder.mkdir()
    params_file = params_folder / "google_sheets_to_qdrant.yaml"
    params_file.write_text(
        "extract:\n"
        f"  type: {extractor_type}\n"
        "  spreadsheet_id: sheet-id\n"
        "  sheet_id: 42\n"
        "load:\n"
        "  type: qdrant\n"
        "  collection_name: documents\n"
        "  record_schema_file: schema/products.json\n"
        "  page_content_field: content\n"
        "  skip_empty_page_content: true\n"
    )
    env_file = tmp_path / ".env"
    env_file.write_text("CLI_TEST_SETTING=loaded\n")
    if use_env_file:
        monkeypatch.delenv("CLI_TEST_SETTING", raising=False)
    else:
        monkeypatch.setenv("CLI_TEST_SETTING", "from-container")
        monkeypatch.setattr(
            cli,
            "load_dotenv",
            lambda *args, **kwargs: pytest.fail(
                "dotenv should not be loaded without --env-file"
            ),
        )

    extractor = FakeExtractor()
    loader = FakeLoader()
    client = object()
    embeddings = object()
    container = FakeContainer(client, embeddings)

    def make_extractor(*, auth_mode: str) -> FakeExtractor:
        assert auth_mode == (
            "adc" if extractor_type == "google-sheets" else "public"
        )
        return extractor

    monkeypatch.setattr(cli, "GoogleSheetsExtractor", make_extractor)

    def make_container(provider: IntegrationProvider) -> FakeContainer:
        assert isinstance(provider, IntegrationProvider)
        return container

    monkeypatch.setattr(cli, "make_container", make_container)

    def make_loader(
        selected_client: object,
        embedding_model: OpenAIEmbeddings,
        *,
        page_content_field: str,
        metadata_fields: list[str] | None,
        skip_empty_page_content: bool,
    ) -> FakeLoader:
        assert selected_client is client
        assert embedding_model is embeddings
        assert page_content_field == "content"
        assert metadata_fields is None
        assert skip_empty_page_content is True
        return loader

    monkeypatch.setattr(cli, "QdrantLoader", make_loader)

    arguments = [
        "batch",
        "ingest",
        "--params-file",
        str(params_file),
        "--batch-size",
        "1",
    ]
    if use_env_file:
        arguments.extend(["--env-file", str(env_file)])
    cli.main(arguments)

    assert loader.records == [{"content": "row"}]
    assert not extractor.opened
    assert not loader.opened
    assert os.environ["CLI_TEST_SETTING"] == (
        "loaded" if use_env_file else "from-container"
    )


def test_cli_rejects_params_without_a_destination(tmp_path) -> None:
    params_file = tmp_path / "invalid.yaml"
    params_file.write_text("extract:\n  spreadsheet_id: sheet-id\n")

    with pytest.raises(SystemExit) as error:
        cli.main(["batch", "ingest", "--params-file", str(params_file)])

    assert error.value.code == 2


def test_params_file_selects_postgres_and_table_schema(tmp_path) -> None:
    params_file = tmp_path / "google_sheets_to_postgres.yaml"
    params_file.write_text(
        "extract:\n"
        "  type: google-sheets\n"
        "  spreadsheet_id: sheet-id\n"
        "  range_name: Products!A:Z\n"
        "load:\n"
        "  type: postgres\n"
        "  record_schema_file: schema/products.json\n"
        "  table_name: products\n"
        "  table_schema: public\n"
    )
    parser = cli._create_parser()
    args = parser.parse_args(["--params-file", str(params_file)])

    extractor_name, extractor_params, loader_name, loader_params = (
        cli._read_params(parser, args)
    )

    assert extractor_name == "google-sheets"
    assert extractor_params == {
        "spreadsheet_id": "sheet-id",
        "range_name": "Products!A:Z",
    }
    assert loader_name == "postgres"
    assert loader_params == {
        "record_schema_file": "schema/products.json",
        "table_name": "products",
        "table_schema": "public",
    }


@pytest.mark.parametrize(
    ("section", "adapter_type", "message"),
    [
        ("extract", "unknown", "unknown extractor"),
        ("load", "unknown", "unknown loader"),
    ],
)
def test_cli_rejects_unknown_adapter_types(
    section: str,
    adapter_type: str,
    message: str,
    capsys: pytest.CaptureFixture[str],
    tmp_path,
) -> None:
    params_file = tmp_path / "unknown.yaml"
    params_file.write_text(
        "extract:\n"
        "  type: google-sheets\n"
        "  spreadsheet_id: sheet-id\n"
        "load:\n"
        "  type: postgres\n"
        "  table_name: products\n"
    )
    content = params_file.read_text().replace(
        f"  type: {'google-sheets' if section == 'extract' else 'postgres'}",
        f"  type: {adapter_type}",
        1,
    )
    params_file.write_text(content)

    with pytest.raises(SystemExit) as error:
        cli.main(["batch", "ingest", "--params-file", str(params_file)])

    assert error.value.code == 2
    assert message in capsys.readouterr().err


def test_cli_exposes_batch_ingest_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        cli.main(["batch", "ingest", "--help"])

    assert error.value.code == 0
    output = capsys.readouterr().out
    assert output.startswith("usage: mercurio batch ingest")
    assert "--params-file" in output
    assert "--env-file" in output
    assert "--batch-size" in output
