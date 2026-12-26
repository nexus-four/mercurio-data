import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

import yaml
from dishka import make_container
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient

from adapter.outbound.extractor.google_sheets.extractor import (
    GoogleSheetsExtractor,
    GoogleSheetsRequest,
)
from adapter.outbound.loader.postgres.loader import PostgresLoader, PostgresLoadParams
from adapter.outbound.loader.qdrant.loader import QdrantLoader, QdrantLoadParams
from application.use_case.batch_ingestion import BatchIngestionUseCase
from container.providers import IntegrationProvider


def _create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract records and load them using a params YAML file."
    )
    _add_ingest_arguments(parser)
    return parser


def _add_ingest_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--params-file",
        type=Path,
        required=True,
        help="YAML file under params/ describing the extractor and loader.",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        help=(
            "Optional dotenv file. If omitted, use environment variables "
            "already set by the host."
        ),
    )
    parser.add_argument("--batch-size", type=int, default=100)


def _create_command_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mercurio",
        description="Run Mercurio data workflows.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    batch_parser = commands.add_parser("batch", help="Run a finite batch workflow.")
    batch_commands = batch_parser.add_subparsers(
        dest="batch_command",
        required=True,
    )
    ingest_parser = batch_commands.add_parser(
        "ingest",
        help="Extract records and load them using a params YAML file.",
    )
    _add_ingest_arguments(ingest_parser)
    ingest_parser.set_defaults(_command_parser=ingest_parser)
    return parser


def _read_params(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
) -> tuple[str, dict[str, object], str, dict[str, object]]:
    if not args.params_file.is_file():
        parser.error(f"params file does not exist: {args.params_file}")

    try:
        config = yaml.safe_load(args.params_file.read_text())
    except yaml.YAMLError as error:
        parser.error(f"invalid params YAML: {error}")
    if not isinstance(config, dict):
        parser.error("params file must contain an object")

    extractor_config = config.get("extract")
    loader_config = config.get("load")
    if not isinstance(extractor_config, dict):
        parser.error("params file must contain an 'extract' object")
    if not isinstance(loader_config, dict):
        parser.error("params file must contain a 'load' object")

    if any(not isinstance(key, str) for key in extractor_config):
        parser.error("'extract' keys must be strings")
    if any(not isinstance(key, str) for key in loader_config):
        parser.error("'load' keys must be strings")

    extractor_name = extractor_config.get("type")
    loader_name = loader_config.get("type")
    if not isinstance(extractor_name, str):
        extractor_name = ""
    if not isinstance(loader_name, str):
        loader_name = ""

    extractor_params = {
        key: value
        for key, value in extractor_config.items()
        if key != "type"
    }
    loader_params = {
        key: value
        for key, value in loader_config.items()
        if key != "type"
    }

    if args.batch_size <= 0:
        parser.error("--batch-size must be greater than zero")

    return extractor_name, extractor_params, loader_name, loader_params


def _run_ingestion(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
) -> None:
    if args.batch_size <= 0:
        parser.error("--batch-size must be greater than zero")

    extractor_name, extractor_params, loader_name, loader_params = _read_params(
        parser,
        args,
    )

    match extractor_name:
        case "google-sheets" | "google-sheets-public":
            extractor = GoogleSheetsExtractor(
                auth_mode=(
                    "adc"
                    if extractor_name == "google-sheets"
                    else "public"
                )
            )
            spreadsheet_id = extractor_params.get("spreadsheet_id")
            sheet_id = extractor_params.get("sheet_id")
            range_name = extractor_params.get("range_name")

            if not isinstance(spreadsheet_id, str) or not spreadsheet_id.strip():
                parser.error(
                    "'extract.spreadsheet_id' must be a non-empty string"
                )
            if sheet_id is not None and (
                not isinstance(sheet_id, int) or isinstance(sheet_id, bool)
            ):
                parser.error("'extract.sheet_id' must be an integer")
            if range_name is not None and (
                not isinstance(range_name, str) or not range_name.strip()
            ):
                parser.error("'extract.range_name' must be a non-empty string")
            if extractor_name == "google-sheets-public":
                if sheet_id is None:
                    parser.error(
                        "'extract.sheet_id' is required for "
                        "google-sheets-public"
                    )
                if range_name is not None:
                    parser.error(
                        "'extract.range_name' is not supported for "
                        "google-sheets-public"
                    )

            source_params = GoogleSheetsRequest(
                spreadsheet_id=spreadsheet_id,
                range_name=range_name,
                sheet_id=sheet_id,
            )
        case _:
            parser.error(f"unknown extractor: {extractor_name}")

    if args.env_file is not None:
        if not args.env_file.is_file():
            parser.error(f"environment file does not exist: {args.env_file}")
        load_dotenv(args.env_file, override=False)

    with make_container(IntegrationProvider()) as container:
        match loader_name:
            case "qdrant":
                page_content_field = loader_params.get(
                    "page_content_field",
                    "text",
                )
                if (
                    not isinstance(page_content_field, str)
                    or not page_content_field.strip()
                ):
                    parser.error(
                        "'load.page_content_field' must be a non-empty string"
                    )

                metadata_fields = loader_params.get("metadata_fields")
                if metadata_fields is not None and (
                    not isinstance(metadata_fields, list)
                    or any(
                        not isinstance(field, str) or not field.strip()
                        for field in metadata_fields
                    )
                ):
                    parser.error(
                        "'load.metadata_fields' must be a list of "
                        "non-empty strings"
                    )
                collection_name = loader_params.get("collection_name")
                if not isinstance(collection_name, str) or not collection_name.strip():
                    parser.error(
                        "'load.collection_name' must be a non-empty string"
                    )
                record_schema_file = loader_params.get("record_schema_file")
                if record_schema_file is not None and (
                    not isinstance(record_schema_file, str)
                    or not record_schema_file.strip()
                ):
                    parser.error(
                        "'load.record_schema_file' must be a non-empty string"
                    )
                skip_empty_page_content = loader_params.get(
                    "skip_empty_page_content",
                    False,
                )
                if not isinstance(skip_empty_page_content, bool):
                    parser.error(
                        "'load.skip_empty_page_content' must be a boolean"
                    )
                loader = QdrantLoader(
                    container.get(QdrantClient),
                    container.get(OpenAIEmbeddings),
                    page_content_field=page_content_field,
                    metadata_fields=metadata_fields,
                    skip_empty_page_content=skip_empty_page_content,
                )
                destination_params = QdrantLoadParams(
                    collection_name=collection_name,
                    record_schema_file=record_schema_file,
                )
            case "postgres":
                table_name = loader_params.get("table_name")
                if not isinstance(table_name, str) or not table_name.strip():
                    parser.error("'load.table_name' must be a non-empty string")
                schema = loader_params.get(
                    "table_schema",
                    loader_params.get("schema"),
                )
                if schema is not None and (
                    not isinstance(schema, str) or not schema.strip()
                ):
                    parser.error("'load.table_schema' must be a non-empty string")
                record_schema_file = loader_params.get("record_schema_file")
                if record_schema_file is not None and (
                    not isinstance(record_schema_file, str)
                    or not record_schema_file.strip()
                ):
                    parser.error(
                        "'load.record_schema_file' must be a non-empty string"
                    )

                loader = container.get(PostgresLoader)
                destination_params = PostgresLoadParams(
                    table_name=table_name,
                    schema=schema,
                    record_schema_file=record_schema_file,
                )
            case _:
                parser.error(f"unknown loader: {loader_name}")

        ingestion = BatchIngestionUseCase(
            extractor,
            source_params,
            loader,
            destination_params,
            batch_size=args.batch_size,
        )
        ingestion.prepare()
        try:
            ingestion.execute()
        finally:
            ingestion.cleanup()


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = _create_command_parser()
    args = parser.parse_args(argv)
    _run_ingestion(args._command_parser, args)

