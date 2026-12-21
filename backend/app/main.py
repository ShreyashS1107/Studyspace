from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.database import create_db_and_tables
from app.routers.documents import router as documents_router
from app.routers.health import router as health_router
from app.routers.subjects import router as subjects_router
from app.routers.syllabus import router as syllabus_router
from app.schemas import RootResponse


@asynccontextmanager
async def lifespan(_app: FastAPI):
    create_db_and_tables()
    yield


app = FastAPI(
    title="StudySpace Backend API",
    version="0.4.0",
    description="Stage 005 backend with Subject Workspace, Syllabus, and Document Library.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Accept", "Content-Type"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(
    _request: Request, _exc: SQLAlchemyError
) -> JSONResponse:
    """Return a safe JSON error without exposing database internals."""
    return JSONResponse(
        status_code=500,
        content={"status": "error", "detail": "Database operation failed"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(
    _request: Request, _exc: Exception
) -> JSONResponse:
    """Return a safe generic JSON error without leaking internals."""
    return JSONResponse(
        status_code=500,
        content={"status": "error", "detail": "Internal server error"},
    )


@app.get("/", response_model=RootResponse, tags=["root"])
async def read_root() -> RootResponse:
    """Basic service metadata endpoint."""
    return RootResponse(
        service=settings.app_name,
        status="ok",
        health_endpoint="/api/health",
    )


app.include_router(health_router)
app.include_router(subjects_router)
app.include_router(syllabus_router)
app.include_router(documents_router)
