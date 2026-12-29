"""FastAPI foundation with document import and immutable reporting."""
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
import asyncio
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from uuid import UUID, uuid4
from fastapi.responses import JSONResponse, FileResponse
from starlette.staticfiles import StaticFiles

from app.config import Settings
from app.api.revisions import BodyLimit, router
from app.api.retrieval import router as retrieval_router
from app.api.assistant import router as assistant_router
from app.assistant.service import AssistantService
from app.retrieval.service import RetrievalService
from app.retrieval.store import MemoryVectorStore, PostgresVectorStore
from app.application.revisions import ServiceError
from app.ingestion.models import ImportIssue
from app.db.memory import MemoryRepository
from app.db.postgres import PostgresRepository

SCHEMA_REVISION = "0005_local_vectors"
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


def create_app(settings: Settings | None = None, db_probe: DbProbe = probe_db, repository=None, embedding_provider=None, vector_store=None, assistant_planner=None) -> FastAPI:
    active_settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield

    service = FastAPI(
        title="AI Business Analyst",
        version="0.10.0",
        description="Document import, scoped retrieval, manual confirmation and deterministic audit.",
        lifespan=lifespan,
    )

    service.state.repository = repository if repository is not None else (
        PostgresRepository(active_settings) if active_settings.db_required else MemoryRepository()
    )
    from app.ai.local import LocalPlanner, LocalEmbeddingProvider, EMBED_DIM
    if active_settings.local_embeddings:
        if embedding_provider is not None and type(embedding_provider) is not LocalEmbeddingProvider:
            raise ValueError("Local mode requires the local provider")
        embedding_provider = embedding_provider or LocalEmbeddingProvider()
    elif embedding_provider is not None and embedding_provider.mode != "test_fixture":
        raise ValueError("Live embedding provider requires the authorization/budget gate")
    if active_settings.local_planner:
        if assistant_planner is not None and type(assistant_planner) is not LocalPlanner:
            raise ValueError("Local mode requires the local planner")
        assistant_planner = assistant_planner or LocalPlanner()
    elif type(assistant_planner) is LocalPlanner:
        raise ValueError("Local planner requires explicit opt-in")
    dimensions = EMBED_DIM if active_settings.local_embeddings else 1536
    if vector_store is None:
        vector_store = PostgresVectorStore(service.state.repository, dimensions) if isinstance(
            service.state.repository,PostgresRepository) else MemoryVectorStore(dimensions)
    service.state.retrieval = RetrievalService(vector_store,embedding_provider)
    service.state.assistant = AssistantService(service.state.repository,service.state.retrieval,active_settings.assistant_engine,assistant_planner)
    service.state.parse_slots = asyncio.Semaphore(2)
    service.add_middleware(BodyLimit)
    service.include_router(router)
    service.include_router(retrieval_router)
    service.include_router(assistant_router)

    # Optional built frontend, same origin; never serve repository or input files.
    web = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    web_available = (web / "index.html").is_file() and (web / "assets").is_dir()
    if web_available:
        service.mount("/assets", StaticFiles(directory=web / "assets"), name="web-assets")

        @service.get("/", include_in_schema=False)
        async def web_index():
            return FileResponse(web / "index.html", headers={"Cache-Control": "no-store"})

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

    @service.get("/api/v1/metrics")
    async def metrics():
        return service.state.assistant.metrics.snapshot()

    @service.get("/api/v1/ai/budget")
    async def budget():
        return await service.state.assistant.budget_summary()

    @service.get("/api/v1/config")
    async def config():
        return {
            "version": service.version,
            "stage": "quality_guardrails_hybrid",
            "web_available": web_available,
            "mcp_transport": "stdio_local_optional",
            "metrics_available": True,
            "assistant_available": True,
            "assistant_mode": service.state.assistant.planner.mode,
            "assistant_engine": service.state.assistant.workflow.engine,
            "live_llm_available": False,
            "local_llm_enabled": active_settings.local_planner,
            "budget_mode": "simulation" if service.state.assistant.simulated else "closed",
            "live_spend_authorized": False,
            "lexical_search_available": True,
            "embeddings_mode": service.state.retrieval.embedding_mode,
            "semantic_search_available": service.state.retrieval.provider is not None,
            "proposal_available": False,
            "ai_mode": "local" if active_settings.local_planner else "not_implemented",
            "import_available": True,
            "reports_api_available": True,
            "storage": service.state.repository.mode,
            "database_required": active_settings.db_required,
        }

    return service


app = create_app()
