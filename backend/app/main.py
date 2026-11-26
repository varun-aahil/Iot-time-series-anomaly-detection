import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .api import auth, history, machines, predict
from .config import Settings
from .db import Database
from .registry import ModelRegistry
from .security import hash_password

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def create_app(settings=None):
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        db = Database(settings.db_path)
        if db.get_user(settings.admin_username) is None:
            db.upsert_user(settings.admin_username, hash_password(settings.admin_password), "admin")
        registry = ModelRegistry(settings)
        registry.load_all()
        registry.restore_context(db)
        app.state.settings = settings
        app.state.db = db
        app.state.registry = registry
        yield

    app = FastAPI(
        title="IoT Anomaly Monitor API",
        version="1.0.0",
        description="Streaming anomaly detection for multi-sensor machine readings.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex or None,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Process-Time-Ms"],
    )

    @app.middleware("http")
    async def add_timing(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time-Ms"] = f"{(time.perf_counter() - t0) * 1000:.1f}"
        return response

    for module in (auth, predict, history, machines):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
