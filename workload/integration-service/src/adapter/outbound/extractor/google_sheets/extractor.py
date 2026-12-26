from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import google.auth
import orjson
import requests
from application.port.outbound.extractor import ExtractorPort
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_SHEETS_READONLY_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
_SHEETS_API_URL = "https://sheets.googleapis.com/v4/spreadsheets"
_PUBLIC_SHEETS_URL = "https://docs.google.com/spreadsheets/d"
_REQUEST_TIMEOUT_SECONDS = 30
_RETRYABLE_STATUS_CODES = (429, 500, 502, 503, 504)
_MAX_RETRIES = 3

type GoogleSheetsAuthMode = Literal["adc", "public"]


@dataclass(frozen=True)
class GoogleSheetsRequest:
    spreadsheet_id: str
    range_name: str | None = None
    sheet_id: int | None = None


class GoogleSheetsExtractor(
    ExtractorPort[GoogleSheetsRequest, dict[str, object]]
):
    def __init__(
        self,
        *,
        auth_mode: GoogleSheetsAuthMode = "adc",
        timeout: float = _REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        if auth_mode not in ("adc", "public"):
            raise ValueError(f"Unsupported Google Sheets auth mode: {auth_mode}")

        self._auth_mode = auth_mode
        self._timeout = timeout
        self._session: requests.Session | None = None

    def open(self) -> None:
        if self._session is not None:
            raise RuntimeError("Google Sheets extractor is already open")

        if self._auth_mode == "adc":
            try:
                credentials, _ = google.auth.default(
                    scopes=[_SHEETS_READONLY_SCOPE]
                )
            except DefaultCredentialsError as error:
                raise RuntimeError(
                    "Google Sheets credentials were not found. Set "
                    "GOOGLE_APPLICATION_CREDENTIALS to a service-account "
                    "JSON file, or configure Application Default Credentials."
                ) from error
            session = AuthorizedSession(credentials)
        else:
            session = requests.Session()

        retry = Retry(
            total=_MAX_RETRIES,
            connect=_MAX_RETRIES,
            read=_MAX_RETRIES,
            status=_MAX_RETRIES,
            backoff_factor=0.5,
            status_forcelist=_RETRYABLE_STATUS_CODES,
            allowed_methods=frozenset({"GET"}),
            respect_retry_after_header=True,
        )
        session.mount("https://", HTTPAdapter(max_retries=retry))
        self._session = session

    def extract(self, params: GoogleSheetsRequest) -> Iterable[dict[str, object]]:
        if not params.spreadsheet_id.strip():
            raise ValueError("spreadsheet_id must not be empty")
        if params.range_name is not None and not params.range_name.strip():
            raise ValueError("range_name must not be empty")

        session = self._require_session()
        spreadsheet_id = quote(params.spreadsheet_id, safe="")

        if self._auth_mode == "public":
            if params.sheet_id is None:
                raise ValueError(
                    "sheet_id is required for public Google Sheets extraction"
                )
            if params.range_name is not None:
                raise ValueError(
                    "range_name is not supported for public Google Sheets extraction"
                )

            response = session.get(
                f"{_PUBLIC_SHEETS_URL}/{spreadsheet_id}/gviz/tq",
                params={
                    "tqx": "out:json",
                    "gid": str(params.sheet_id),
                },
                timeout=self._timeout,
            )
            response.raise_for_status()
            yield from self._extract_public_rows(response.content)
            return

        if params.range_name is None and params.sheet_id is None:
            range_name = "A:ZZ"
        elif params.range_name is None:
            range_name = None
        else:
            range_name = params.range_name

        if range_name is None:
            range_name = self._range_for_sheet_id(
                session,
                spreadsheet_id,
                params.sheet_id,
            )
        range_name = quote(range_name, safe="")
        response = session.get(
            f"{_SHEETS_API_URL}/{spreadsheet_id}/values/{range_name}",
            params={
                "majorDimension": "ROWS",
                "valueRenderOption": "UNFORMATTED_VALUE",
                "dateTimeRenderOption": "FORMATTED_STRING",
            },
            timeout=self._timeout,
        )
        response.raise_for_status()
        yield from self._extract_rows(response.content)

    def _range_for_sheet_id(
        self,
        session: requests.Session,
        spreadsheet_id: str,
        sheet_id: int | None,
    ) -> str:
        response = session.get(
            f"{_SHEETS_API_URL}/{spreadsheet_id}",
            params={"fields": "sheets(properties(sheetId,title))"},
            timeout=self._timeout,
        )
        response.raise_for_status()
        payload = orjson.loads(response.content)
        if not isinstance(payload, dict):
            raise TypeError("Google Sheets API response must be an object")

        sheets = payload.get("sheets")
        if not isinstance(sheets, list):
            raise TypeError("Google Sheets API 'sheets' must be a list")
        for sheet in sheets:
            if not isinstance(sheet, dict):
                raise TypeError("Google Sheets API sheet entries must be objects")
            properties = sheet.get("properties")
            if not isinstance(properties, dict):
                raise TypeError("Google Sheets API sheet properties must be an object")
            if properties.get("sheetId") == sheet_id:
                title = properties.get("title")
                if not isinstance(title, str) or not title:
                    raise ValueError("Google Sheets sheet title must not be empty")
                escaped_title = title.replace("'", "''")
                return f"'{escaped_title}'!A:ZZ"

        raise ValueError(f"Google Sheets sheet ID '{sheet_id}' does not exist")

    def close(self) -> None:
        session = self._session
        self._session = None
        if session is not None:
            session.close()

    def _require_session(self) -> requests.Session:
        if self._session is None:
            raise RuntimeError("Google Sheets extractor is not open")
        return self._session

    @staticmethod
    def _extract_rows(content: bytes) -> Iterable[dict[str, object]]:
        payload = orjson.loads(content)
        if not isinstance(payload, dict):
            raise TypeError("Google Sheets API response must be an object")

        rows = payload.get("values", [])
        if not isinstance(rows, list):
            raise TypeError("Google Sheets API 'values' must be a list")
        if not rows:
            return

        raw_headers = rows[0]
        if not isinstance(raw_headers, list):
            raise TypeError("Google Sheet header row must be a list")
        if not raw_headers:
            raise ValueError("Google Sheet must have a non-empty header row")

        headers: list[str] = []
        for header in raw_headers:
            if not isinstance(header, str):
                raise TypeError("Google Sheet headers must be strings")
            if not header.strip():
                raise ValueError("Google Sheet headers must be non-empty strings")
            headers.append(header.strip())
        if len(set(headers)) != len(headers):
            raise ValueError("Google Sheet headers must be unique")

        header_count = len(headers)
        for row_number, row in enumerate(rows[1:], start=2):
            if not isinstance(row, list):
                raise TypeError(f"Google Sheets row {row_number} must be a list")
            if len(row) > header_count:
                raise ValueError(
                    f"Google Sheets row {row_number} has more cells than the header"
                )
            if not row or all(cell is None or cell == "" for cell in row):
                continue

            if len(row) == header_count:
                record = dict(zip(headers, row))
            else:
                record: dict[str, object] = dict.fromkeys(headers)
                for index, cell in enumerate(row):
                    record[headers[index]] = cell
            yield record

    @staticmethod
    def _extract_public_rows(content: bytes) -> Iterable[dict[str, object]]:
        prefix = b"google.visualization.Query.setResponse("
        suffix = b");"
        content = content.lstrip()
        anti_xssi_prefix = b"/*O_o*/"
        if content.startswith(anti_xssi_prefix):
            content = content[len(anti_xssi_prefix) :].lstrip()
        if not content.startswith(prefix) or not content.rstrip().endswith(suffix):
            raise ValueError("Unexpected public Google Sheets response format")

        response_body = content[len(prefix) :].rstrip()
        payload = orjson.loads(response_body[: -len(suffix)])
        if not isinstance(payload, dict):
            raise TypeError("Google Sheets public response must be an object")
        if payload.get("status") != "ok":
            raise RuntimeError(
                f"Google Sheets public query failed: {payload.get('errors')}"
            )

        table = payload.get("table")
        if not isinstance(table, dict):
            raise TypeError("Google Sheets public response 'table' must be an object")
        columns = table.get("cols")
        rows = table.get("rows")
        if not isinstance(columns, list) or not isinstance(rows, list):
            raise TypeError(
                "Google Sheets public response must contain column and row lists"
            )

        headers: list[str] = []
        for column in columns:
            if not isinstance(column, dict):
                raise TypeError("Google Sheets public column must be an object")
            label = column.get("label")
            if not isinstance(label, str):
                raise ValueError("Google Sheet headers must be non-empty strings")
            headers.append(label.strip())

        if any(headers) and not all(headers):
            raise ValueError("Google Sheet headers must be non-empty strings")

        values: list[list[object]] = [headers] if any(headers) else []
        for row_number, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                raise TypeError(
                    f"Google Sheets public row {row_number} must be an object"
                )
            cells = row.get("c")
            if cells is None:
                values.append([])
                continue
            if not isinstance(cells, list):
                raise TypeError(
                    f"Google Sheets public row {row_number} cells must be a list"
                )

            row_values: list[object] = []
            for cell in cells:
                if cell is None:
                    row_values.append(None)
                elif isinstance(cell, dict):
                    row_values.append(cell.get("v"))
                else:
                    raise TypeError(
                        f"Google Sheets public row {row_number} cell "
                        "must be an object or null"
                    )
            values.append(row_values)

        yield from GoogleSheetsExtractor._extract_rows(orjson.dumps({"values": values}))
