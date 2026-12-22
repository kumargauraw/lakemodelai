from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from app import auth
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

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(ai_modeling.router)
app.include_router(imports.router)
app.include_router(databricks.router)
app.include_router(exports.router)
app.include_router(settings_router.router)
app.include_router(standards.router)
app.include_router(mcp.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "lakemodel-ai-backend"}
