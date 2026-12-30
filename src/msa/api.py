"""本機網頁服務：API 與編譯好的畫面。"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from msa import CATEGORIES, __version__


class Health(BaseModel):
    version: str
    categories: list[str]


def create_app(dist: Path) -> FastAPI:
    app = FastAPI(
        title="MSA",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    # 只接受本機網址，避免外部網頁借瀏覽器連進來。
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/api/health")
    def health() -> Health:
        return Health(version=__version__, categories=list(CATEGORIES))

    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
