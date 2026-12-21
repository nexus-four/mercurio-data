from typing import Protocol, Sequence


class LoaderPort[ParamsT, RecordT](Protocol):
    def open(self) -> None:
        """Establish the destination connection for loading."""
        ...

    def load(self, params: ParamsT, records: Sequence[RecordT]) -> None:
        """Load records into the destination system."""
        ...

    def close(self) -> None:
        """Release the destination connection after loading."""
        ...
