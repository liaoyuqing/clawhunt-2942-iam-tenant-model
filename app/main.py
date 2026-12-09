"""FastAPI entry point: domain errors become {code, message} JSON."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.api.iam_orgs import router as iam_read_router
from app.api.sites_write import router as iam_write_router
from app.errors import DomainError


def install_error_handlers(app: FastAPI) -> None:
    """Map DomainError to its status and {code, message} body."""

    @app.exception_handler(DomainError)
    async def _domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
        )

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": "HTTP_ERROR", "message": str(exc.detail)},
        )


def create_app() -> FastAPI:
    """Application factory; the database URL is only read when a request runs."""
    app = FastAPI(
        title="Member Space Platform - IAM tenant base",
        version="0.1.0",
        description="Multi-tenant group/club base tables and read-only IAM views.",
    )
    install_error_handlers(app)
    app.include_router(iam_read_router)
    app.include_router(iam_write_router)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
