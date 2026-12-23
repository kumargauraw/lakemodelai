from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app import auth
from app.auth import require_user
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.routers import (
    ai_modeling,
    databricks,
    exports,
    imports,
    mcp,
    projects,
    settings as settings_router,
    standards,
)
from app.seed import seed_initial_demo_data


def _ensure_sqlite_migrations():
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        if "workspace_settings" in tables:
            cols = {c["name"] for c in insp.get_columns("workspace_settings")}
            if "standards_version" not in cols:
                conn.execute(text("ALTER TABLE workspace_settings ADD COLUMN standards_version VARCHAR(40) DEFAULT 'v2.0'"))
            if "standards_min_approvals" not in cols:
                conn.execute(text("ALTER TABLE workspace_settings ADD COLUMN standards_min_approvals INTEGER DEFAULT 2"))
            if "mcp_connector_token" not in cols:
                conn.execute(text("ALTER TABLE workspace_settings ADD COLUMN mcp_connector_token VARCHAR(120) DEFAULT ''"))
        if "projects" in tables:
            pcols = {c["name"] for c in insp.get_columns("projects")}
            if "revision" not in pcols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN revision INTEGER DEFAULT 1"))
            if "locked_by" not in pcols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN locked_by VARCHAR(120) DEFAULT ''"))
            if "locked_at" not in pcols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN locked_at DATETIME"))
            if "target_platform" not in pcols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN target_platform VARCHAR(40) DEFAULT 'databricks'"))
            if "created_by_user_id" not in pcols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN created_by_user_id VARCHAR(36)"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_migrations()
    db = SessionLocal()
    try:
        seed_initial_demo_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="LakeModel AI — Databricks Medallion Data Modeling SaaS",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip() and o.strip() != "*"]
if not origins:
    origins = ["http://localhost:3000", "http://127.0.0.1:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Public auth/health routes (explicitly unauthenticated):
#   GET  /api/health
#   GET  /api/auth/me
#   POST /api/auth/register/request-otp
#   POST /api/auth/login/request-otp
#   POST /api/auth/verify-otp
#   POST /api/auth/logout
app.include_router(auth.router)

# Default-deny: ALL workspace/model/AI/import/export/settings/standards routes require a valid session.
_auth_deps = [Depends(require_user)]
app.include_router(projects.router, dependencies=_auth_deps)
app.include_router(ai_modeling.router, dependencies=_auth_deps)
app.include_router(imports.router, dependencies=_auth_deps)
app.include_router(databricks.router, dependencies=_auth_deps)
app.include_router(exports.router, dependencies=_auth_deps)
app.include_router(settings_router.router, dependencies=_auth_deps)
app.include_router(standards.router, dependencies=_auth_deps)

# MCP router enforces per-route auth:
#   - /api/mcp/config & /api/mcp/rotate-token -> require_user / require_admin
#   - /api/mcp & /api/mcp/c/{token} -> strict MCP Bearer / path token auth on every method
app.include_router(mcp.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "lakemodel-ai-backend"}
