from collections.abc import Iterable, Sequence

import pytest

from application.use_case.batch_ingestion import BatchIngestionUseCase


class FakeExtractor:
    def __init__(self, records: Iterable[dict[str, object]]) -> None:
        self.records = records
        self.is_open = False

    def open(self) -> None:
        self.is_open = True

    def extract(
        self,
        params: str,
    ) -> Iterable[dict[str, object]]:
        assert params == "source"
        assert self.is_open
        return iter(self.records)

    def close(self) -> None:
        self.is_open = False


class FakeLoader:
    def __init__(self) -> None:
        self.is_open = False
        self.batches: list[list[dict[str, object]]] = []

    def open(self) -> None:
        self.is_open = True

    def load(
        self,
        params: str,
        records: Sequence[dict[str, object]],
    ) -> None:
        assert params == "destination"
        assert self.is_open
        self.batches.append(list(records))

    def close(self) -> None:
        self.is_open = False


def test_execute_extracts_and_loads_in_batches(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO")
    extractor = FakeExtractor(
        [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}, {"id": 5}]
    )
    loader = FakeLoader()
    ingestion = BatchIngestionUseCase(
        extractor,
        "source",
        loader,
        "destination",
        batch_size=2,
    )

    ingestion.prepare()
    ingestion.execute()

    assert loader.batches == [
        [{"id": 1}, {"id": 2}],
        [{"id": 3}, {"id": 4}],
        [{"id": 5}],
    ]
    assert "Loaded batch 1; 2 records loaded so far" in caplog.text
    assert "Ingestion completed: extracted 5 records, loaded 5 records in 3 batches" in caplog.text

    ingestion.cleanup()
    assert not extractor.is_open
    assert not loader.is_open


def test_execute_requires_prepare() -> None:
    ingestion = BatchIngestionUseCase(
        FakeExtractor([]),
        "source",
        FakeLoader(),
        "destination",
    )

    with pytest.raises(RuntimeError, match="not prepared"):
        ingestion.execute()


def test_execute_only_once_per_prepared_lifecycle() -> None:
    ingestion = BatchIngestionUseCase(
        FakeExtractor([{"id": 1}]),
        "source",
        FakeLoader(),
        "destination",
    )
    ingestion.prepare()
    ingestion.execute()

    with pytest.raises(RuntimeError, match="already executed"):
        ingestion.execute()

    ingestion.cleanup()


def test_rejects_non_positive_batch_size() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        BatchIngestionUseCase(
            FakeExtractor([]),
            "source",
            FakeLoader(),
            "destination",
            batch_size=0,
        )
