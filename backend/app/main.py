"""FastAPI foundation with document import and immutable reporting."""
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from uuid import UUID, uuid4
from fastapi.responses import JSONResponse

from app.config import Settings
from app.api.revisions import BodyLimit, router
from app.application.revisions import ServiceError
from app.ingestion.models import ImportIssue
from app.db.memory import MemoryRepository
from app.db.postgres import PostgresRepository

SCHEMA_REVISION = "0002_import_revisions"
DbProbe = Callable[[Settings], Awaitable[None]]


async def probe_db(settings: Settings) -> None:
    # Optional import lets domain and offline health tests run without a DB driver.
    import asyncpg

    connection = await asyncpg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=settings.postgres_password,
        database=settings.postgres_db,
        timeout=2,
        command_timeout=2,
    )
    try:
        vector = await connection.fetchval(
            "SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')"
        )
        version = await connection.fetchval("SELECT version_num FROM alembic_version")
        if not vector or version != SCHEMA_REVISION:
            raise RuntimeError("Database migration or extension missing")
    finally:
        await connection.close(timeout=2)


def create_app(settings: Settings | None = None, db_probe: DbProbe = probe_db, repository=None) -> FastAPI:
    active_settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield

    service = FastAPI(
        title="AI Business Analyst",
        version="0.2.0",
        description="Document import, manual confirmation and deterministic audit.",
        lifespan=lifespan,
    )

    service.state.repository = repository if repository is not None else (
        PostgresRepository(active_settings) if active_settings.db_required else MemoryRepository()
    )
    service.state.parse_slots = asyncio.Semaphore(2)
    service.add_middleware(BodyLimit)
    service.include_router(router)

    @service.exception_handler(ImportIssue)
    @service.exception_handler(ServiceError)
    async def application_error(request: Request, exc):
        details = [exc.details] if isinstance(exc, ImportIssue) and exc.details else []
        return JSONResponse(status_code=exc.status, content={"error": {
            "code": exc.code, "message": exc.message, "details": details},
            "request_id": str(uuid4())})

    @service.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc):
        return JSONResponse(status_code=422, content={"error": {
            "code": "INVALID_REQUEST", "message": "Некорректные параметры запроса",
            "details": [{"field": ".".join(str(x) for x in e["loc"]), "reason_code": e["type"]}
                        for e in exc.errors()]}, "request_id": str(uuid4())})

    @service.exception_handler(HTTPException)
    async def http_error(request: Request, exc):
        return JSONResponse(status_code=exc.status_code, content={"error": {
            "code": "HTTP_ERROR", "message": "Запрос не выполнен", "details": []},
            "request_id": str(uuid4())})

    @service.get("/health/live")
    async def live():
        return {"status": "alive"}

    @service.get("/health/ready")
    async def ready():
        if not active_settings.db_required:
            return {"status": "ready", "mode": "offline_core", "database": "not_configured", "storage": "memory_volatile"}
        try:
            async with asyncio.timeout(3):
                await db_probe(active_settings)
        except Exception:
            # Do not disclose driver messages, credentials, DSN or stack traces.
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "mode": "database_required",
                         "database": "unavailable_or_unmigrated"},
            )
        return {"status": "ready", "mode": "database_required", "database": "ready"}

    @service.get("/api/v1/config")
    async def config():
        return {
            "version": service.version,
            "stage": "document_import",
            "ai_mode": "not_implemented",
            "import_available": True,
            "reports_api_available": True,
            "storage": service.state.repository.mode,
            "database_required": active_settings.db_required,
        }

    return service


app = create_app()
