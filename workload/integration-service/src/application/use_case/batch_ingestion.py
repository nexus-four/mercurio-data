import logging

from application.port.inbound.ingestion import IngestionPort
from application.port.outbound.extractor import ExtractorPort
from application.port.outbound.loader import LoaderPort

logger = logging.getLogger(__name__)


class BatchIngestionUseCase[
    ExtractorParamsT,
    LoaderParamsT,
    RecordT,
] (IngestionPort):
    def __init__(
        self,
        extractor: ExtractorPort[ExtractorParamsT, RecordT],
        extractor_params: ExtractorParamsT,
        loader: LoaderPort[LoaderParamsT, RecordT],
        loader_params: LoaderParamsT,
        *,
        batch_size: int = 100,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero")

        self._extractor = extractor
        self._extractor_params = extractor_params
        self._loader = loader
        self._loader_params = loader_params
        self._batch_size = batch_size
        self._prepared = False
        self._executed = False

    def prepare(self) -> None:
        if self._prepared:
            raise RuntimeError("Ingestion is already prepared")

        logger.info("Opening source extractor")
        self._extractor.open()
        try:
            logger.info("Opening destination loader")
            self._loader.open()
        except Exception:
            logger.exception("Failed to open destination loader")
            self._extractor.close()
            raise
        self._prepared = True
        logger.info("Ingestion prepared")

    def execute(self) -> None:
        if not self._prepared:
            raise RuntimeError("Ingestion is not prepared")
        if self._executed:
            raise RuntimeError("Ingestion has already executed")

        logger.info("Starting ingestion with batch size %d", self._batch_size)
        extracted_count = 0
        loaded_count = 0
        batch_count = 0
        batch: list[RecordT] = []

        try:
            for record in self._extractor.extract(self._extractor_params):
                batch.append(record)
                extracted_count += 1
                if len(batch) == self._batch_size:
                    batch_count += 1
                    logger.info(
                        "Loading batch %d containing %d records",
                        batch_count,
                        len(batch),
                    )
                    self._loader.load(self._loader_params, batch)
                    loaded_count += len(batch)
                    logger.info(
                        "Loaded batch %d; %d records loaded so far",
                        batch_count,
                        loaded_count,
                    )
                    batch = []

            if batch:
                batch_count += 1
                logger.info(
                    "Loading final batch %d containing %d records",
                    batch_count,
                    len(batch),
                )
                self._loader.load(self._loader_params, batch)
                loaded_count += len(batch)
                logger.info(
                    "Loaded batch %d; %d records loaded so far",
                    batch_count,
                    loaded_count,
                )
        except Exception:
            logger.exception(
                "Ingestion failed after extracting %d records and loading "
                "%d records",
                extracted_count,
                loaded_count,
            )
            raise

        self._executed = True
        logger.info(
            "Ingestion completed: extracted %d records, loaded %d records "
            "in %d batches",
            extracted_count,
            loaded_count,
            batch_count,
        )

    def cleanup(self) -> None:
        if not self._prepared:
            return

        logger.info("Closing destination loader")
        try:
            self._loader.close()
        finally:
            logger.info("Closing source extractor")
            self._extractor.close()
            self._prepared = False
            self._executed = False
        logger.info("Ingestion resources closed")