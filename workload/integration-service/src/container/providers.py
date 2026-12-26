from collections.abc import Iterator

from adapter.outbound.loader.postgres.loader import PostgresLoader
from adapter.outbound.loader.qdrant.loader import QdrantLoader
from dishka import Provider, Scope, provide
from container.clients import (
    create_openai_embeddings,
    create_postgres_engine,
    create_qdrant_client,
)
from langchain_openai import OpenAIEmbeddings
from qdrant_client import QdrantClient
from sqlalchemy.engine import Engine


class IntegrationProvider(Provider):
    @provide(scope=Scope.APP)
    def postgres_engine(self) -> Iterator[Engine]:
        yield from create_postgres_engine()

    @provide(scope=Scope.APP)
    def qdrant_client(self) -> Iterator[QdrantClient]:
        yield from create_qdrant_client()

    @provide(scope=Scope.APP)
    def embeddings(self) -> OpenAIEmbeddings:
        return create_openai_embeddings()

    @provide(scope=Scope.APP)
    def qdrant_loader(
        self,
        qdrant_client: QdrantClient,
        embeddings: OpenAIEmbeddings,
    ) -> QdrantLoader:
        return QdrantLoader(qdrant_client, embeddings)

    @provide(scope=Scope.APP)
    def postgres_loader(self, postgres_engine: Engine) -> PostgresLoader:
        return PostgresLoader(postgres_engine)
