from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.database import create_db_and_tables
from app.routers.assistant import router as assistant_router
from app.routers.documents import router as documents_router
from app.routers.exams import router as exams_router
from app.routers.health import router as health_router
from app.routers.planner import router as planner_router
from app.routers.research import router as research_router
from app.routers.search import router as search_router
from app.routers.subjects import router as subjects_router
from app.routers.syllabus import router as syllabus_router
from app.routers.visual_learning import router as visual_learning_router
from app.schemas import RootResponse


@asynccontextmanager
async def lifespan(_app: FastAPI):
    create_db_and_tables()
    yield


app = FastAPI(
    title="StudySpace Backend API",
    version="0.11.0",
    description="Stage 012 backend with Assignment & Research, Visual Learning, Exam Mode, Academic Planner, Study Assistant, Search, and Document Pipeline.",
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
app.include_router(search_router)
app.include_router(assistant_router)
app.include_router(planner_router)
app.include_router(exams_router)
app.include_router(visual_learning_router)
app.include_router(research_router)
