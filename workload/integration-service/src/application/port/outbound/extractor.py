from typing import Protocol, Iterable


class ExtractorPort[ParamsT, RecordT](Protocol):
    def open(self) -> None:
        """Establish the source connection for extraction."""
        ...

    def extract(self, params: ParamsT) -> Iterable[RecordT]:
        """Extract records from the source system."""
        ...

    def close(self) -> None:
        """Release the source connection after extraction."""
        ...
