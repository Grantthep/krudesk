import logging
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.errors import install_error_handlers
from app.routers import (
    attendance,
    audit_log,
    auth,
    classes,
    invites,
    invoices,
    school,
    students,
)

logging.basicConfig(level=logging.INFO)

app = FastAPI(
    title="KruDesk API",
    version="0.1.0",
    description="Multi-tenant SaaS for tutoring schools. Log in via /auth/login; "
    "the session cookie authenticates every other call.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
install_error_handlers(app)

api = APIRouter(prefix="/api/v1")
for module in (auth, invites, school, students, classes, attendance, invoices, audit_log):
    api.include_router(module.router)


@api.get("/health", tags=["ops"])
def health():
    return {"status": "ok"}


app.include_router(api)


class SPAStaticFiles(StaticFiles):
    """Serves the built React app; unknown paths fall back to index.html for client routing."""

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or scope["path"].startswith("/api/"):
                raise
            return await super().get_response("index.html", scope)


if settings.static_dir and Path(settings.static_dir).is_dir():
    app.mount("/", SPAStaticFiles(directory=settings.static_dir, html=True), name="web")
