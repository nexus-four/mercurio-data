import inspect

import pytest
from adapter.outbound.extractor.google_sheets import extractor as extractor_module
from adapter.outbound.extractor.google_sheets.extractor import (
    GoogleSheetsExtractor,
    GoogleSheetsRequest,
)
from google.auth.exceptions import DefaultCredentialsError
from requests.adapters import HTTPAdapter


class FakeCredentials:
    pass


class FakeResponse:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def raise_for_status(self) -> None:
        return None


class FakeAuthorizedSession:
    def __init__(
        self,
        credentials: FakeCredentials,
        responses: list[FakeResponse],
    ) -> None:
        self.credentials = credentials
        self.responses = iter(responses)
        self.calls: list[tuple[str, dict[str, str], float]] = []
        self.mounts: dict[str, object] = {}
        self.closed = False

    def mount(self, prefix: str, adapter: object) -> None:
        self.mounts[prefix] = adapter

    def get(
        self,
        url: str,
        *,
        params: dict[str, str],
        timeout: float,
    ) -> FakeResponse:
        self.calls.append((url, params, timeout))
        return next(self.responses)

    def close(self) -> None:
        self.closed = True


def create_fake_extractor(
    monkeypatch: pytest.MonkeyPatch,
    responses: list[FakeResponse],
) -> tuple[
    GoogleSheetsExtractor,
    FakeCredentials,
    FakeAuthorizedSession,
    list[list[str]],
]:
    credentials = FakeCredentials()
    session = FakeAuthorizedSession(credentials, responses)
    requested_scopes: list[list[str]] = []

    def default_credentials(*, scopes: list[str]) -> tuple[FakeCredentials, None]:
        requested_scopes.append(scopes)
        return credentials, None

    monkeypatch.setattr(
        extractor_module.google.auth,
        "default",
        default_credentials,
    )
    monkeypatch.setattr(
        extractor_module,
        "AuthorizedSession",
        lambda auth_credentials: session,
    )
    return GoogleSheetsExtractor(), credentials, session, requested_scopes


def test_extracts_row_dicts_and_closes_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extractor, _, session, requested_scopes = create_fake_extractor(
        monkeypatch,
        [
            FakeResponse(
                b'{"values":[["id","name"],["customer-1","Ada"],["customer-2"]]}'
            )
        ],
    )
    extractor.open()

    result = extractor.extract(
        GoogleSheetsRequest("sheet/id", "Customers!A:C")
    )
    assert inspect.isgenerator(result)
    assert list(result) == [
        {"id": "customer-1", "name": "Ada"},
        {"id": "customer-2", "name": None},
    ]
    extractor.close()

    assert requested_scopes == [
        ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    ]
    assert session.credentials is not None
    assert session.calls == [
        (
            (
                "https://sheets.googleapis.com/v4/spreadsheets/"
                "sheet%2Fid/values/Customers%21A%3AC"
            ),
            {
                "majorDimension": "ROWS",
                "valueRenderOption": "UNFORMATTED_VALUE",
                "dateTimeRenderOption": "FORMATTED_STRING",
            },
            30,
        )
    ]
    adapter = session.mounts["https://"]
    assert isinstance(adapter, HTTPAdapter)
    assert adapter.max_retries.status_forcelist == (429, 500, 502, 503, 504)
    assert adapter.max_retries.allowed_methods == frozenset({"GET"})
    assert session.closed


def test_extracts_with_request_specific_spreadsheet_and_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extractor, _, session, _ = create_fake_extractor(
        monkeypatch,
        [
            FakeResponse(b'{"values":[["id"],["first"]]}'),
            FakeResponse(b'{"values":[["id"],["second"]]}'),
        ],
    )
    extractor.open()

    first = list(extractor.extract(GoogleSheetsRequest("sheet-1", "Sheet1!A:Z")))
    second = list(extractor.extract(GoogleSheetsRequest("sheet-2", "Orders!A:C")))
    extractor.close()

    assert first == [{"id": "first"}]
    assert second == [{"id": "second"}]
    assert session.calls[1][0].endswith("sheet-2/values/Orders%21A%3AC")


def test_extracts_sheet_from_gid_in_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    extractor, _, session, _ = create_fake_extractor(
        monkeypatch,
        [
            FakeResponse(
                b'{"sheets":[{"properties":{"sheetId":42,"title":"Products"}}]}'
            ),
            FakeResponse(b'{"values":[["id"],["product-1"]]}'),
        ],
    )
    extractor.open()

    rows = list(extractor.extract(GoogleSheetsRequest("sheet-id", sheet_id=42)))
    extractor.close()

    assert rows == [{"id": "product-1"}]
    assert session.calls[0][1] == {
        "fields": "sheets(properties(sheetId,title))",
    }
    assert session.calls[1][0].endswith(
        "sheet-id/values/%27Products%27%21A%3AZZ"
    )


def test_requires_open_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    extractor, _, _, _ = create_fake_extractor(monkeypatch, [])

    with pytest.raises(RuntimeError, match="not open"):
        list(extractor.extract(GoogleSheetsRequest("sheet-id", "Sheet1!A:Z")))


def test_open_explains_missing_application_default_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_credentials(*, scopes: list[str]) -> tuple[None, None]:
        raise DefaultCredentialsError("credentials missing")

    monkeypatch.setattr(
        extractor_module.google.auth,
        "default",
        missing_credentials,
    )

    with pytest.raises(RuntimeError, match="GOOGLE_APPLICATION_CREDENTIALS"):
        GoogleSheetsExtractor().open()


def test_public_extractor_reads_typed_rows_without_google_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = (
        b"/*O_o*/\n"
        b"google.visualization.Query.setResponse("
        b'{"status":"ok","table":{"cols":['
        b'{"label":"product_id","type":"string"},'
        b'{"label":"price","type":"number"},'
        b'{"label":"is_active","type":"boolean"}],'
        b'"rows":[{"c":[{"v":"p-1"},{"v":12.5},{"v":true}]}]}});'
    )
    session = FakeAuthorizedSession(
        FakeCredentials(),
        [FakeResponse(content)],
    )
    monkeypatch.setattr(
        extractor_module.requests,
        "Session",
        lambda: session,
    )
    monkeypatch.setattr(
        extractor_module.google.auth,
        "default",
        lambda **kwargs: pytest.fail("public extraction must not use ADC"),
    )
    extractor = GoogleSheetsExtractor(auth_mode="public")
    extractor.open()

    records = list(
        extractor.extract(
            GoogleSheetsRequest("public-sheet", sheet_id=42)
        )
    )

    assert records == [
        {"product_id": "p-1", "price": 12.5, "is_active": True}
    ]
    assert session.calls == [
        (
            "https://docs.google.com/spreadsheets/d/public-sheet/gviz/tq",
            {"tqx": "out:json", "gid": "42"},
            30,
        )
    ]
    extractor.close()
    assert session.closed


def test_public_extractor_uses_first_row_when_column_labels_are_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = (
        b"google.visualization.Query.setResponse("
        b'{"status":"ok","table":{"cols":['
        b'{"id":"A","label":"","type":"string"},'
        b'{"id":"B","label":"","type":"string"}],'
        b'"rows":[{"c":[{"v":"product_category_name"},'
        b'{"v":"product_category_name_english"}]},'
        b'{"c":[{"v":"beleza_saude"},{"v":"health_beauty"}]}]}});'
    )
    session = FakeAuthorizedSession(
        FakeCredentials(),
        [FakeResponse(content)],
    )
    monkeypatch.setattr(
        extractor_module.requests,
        "Session",
        lambda: session,
    )
    extractor = GoogleSheetsExtractor(auth_mode="public")
    extractor.open()

    records = list(
        extractor.extract(
            GoogleSheetsRequest("public-sheet", sheet_id=42)
        )
    )

    assert records == [
        {
            "product_category_name": "beleza_saude",
            "product_category_name_english": "health_beauty",
        }
    ]
    extractor.close()


@pytest.mark.parametrize(
    ("spreadsheet_id", "range_name", "message"),
    [
        (" ", "Sheet1!A:Z", "spreadsheet_id must not be empty"),
        ("sheet-id", " ", "range_name must not be empty"),
    ],
)
def test_rejects_empty_request_values(
    monkeypatch: pytest.MonkeyPatch,
    spreadsheet_id: str,
    range_name: str,
    message: str,
) -> None:
    extractor, _, _, _ = create_fake_extractor(monkeypatch, [])
    extractor.open()

    with pytest.raises(ValueError, match=message):
        list(extractor.extract(GoogleSheetsRequest(spreadsheet_id, range_name)))

    extractor.close()
