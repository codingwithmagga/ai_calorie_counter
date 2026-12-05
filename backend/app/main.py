from fastapi import FastAPI
from pydantic import BaseModel

from app.errors import install_error_handlers
from app.routes_auth import router as auth_router
from app.routes_diary import router as diary_router
from app.routes_foods import router as foods_router
from app.settings import Settings, load_settings


class HealthResponse(BaseModel):
    status: str


class AppInfoResponse(BaseModel):
    min_app_version: str
    apk_url: str | None


def create_app(settings: Settings) -> FastAPI:
    # API documentation and the schema are development tools only.
    app = FastAPI(
        title="NutriLog API",
        version="0.1.0",
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )

    install_error_handlers(app)
    app.include_router(auth_router)
    app.include_router(foods_router)
    app.include_router(diary_router)

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/app-info", response_model=AppInfoResponse)
    def app_info() -> AppInfoResponse:
        """Public: lets an installed app learn whether it is too old."""
        return AppInfoResponse(
            min_app_version=settings.min_app_version, apk_url=settings.apk_url
        )

    return app


app = create_app(load_settings())
