from dishka import make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from infrastructure.providers import IntegrationProvider


def create_app() -> FastAPI:
    app = FastAPI(title="Integration Service", version="0.1.0")
    setup_dishka(
        container=make_async_container(IntegrationProvider()),
        app=app,
    )

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
