"""FastAPI foundation. No financial upload/AI endpoints until their actual milestones."""
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
import asyncio

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.config import Settings

SCHEMA_REVISION = "0001_enable_vector"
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


def create_app(settings: Settings | None = None, db_probe: DbProbe = probe_db) -> FastAPI:
    active_settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield

    service = FastAPI(
        title="AI Business Analyst",
        version="0.1.0",
        description="Development checkpoint: infrastructure and pure financial core.",
        lifespan=lifespan,
    )

    @service.get("/health/live")
    async def live():
        return {"status": "alive"}

    @service.get("/health/ready")
    async def ready():
        if not active_settings.db_required:
            return {"status": "ready", "mode": "offline_core", "database": "not_configured"}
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
            "stage": "financial_core",
            "ai_mode": "not_implemented",
            "import_available": False,
            "reports_api_available": False,
            "database_required": active_settings.db_required,
        }

    return service


app = create_app()
