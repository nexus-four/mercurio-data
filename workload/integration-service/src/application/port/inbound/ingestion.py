from typing import Protocol


class IngestionPort(Protocol):
    def prepare(self) -> None:
        """Prepare the ingestion process."""
        ...

    def execute(self) -> None:
        """Execute the ingestion process."""
        ...

    def cleanup(self) -> None:
        """Clean up after the ingestion process."""
        ...