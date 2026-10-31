from contextlib import asynccontextmanager
import sqlite3

from fastapi import FastAPI, HTTPException, Request

from .core.config import Settings
from .core.database import Database


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database = Database(settings or Settings.from_environment())
        database.initialize()
        app.state.database = database
        yield

    app = FastAPI(title="Smart Learning Platform", lifespan=lifespan)

    @app.get("/api/health", tags=["platform"])
    def health(request: Request):
        try:
            return request.app.state.database.health()
        except sqlite3.Error as error:
            raise HTTPException(503, "Database unavailable") from error

    return app


def get_database(request: Request) -> Database:
    """Future A/B/C routes can use Depends(get_database). No shared connection."""
    return request.app.state.database


app = create_app()
