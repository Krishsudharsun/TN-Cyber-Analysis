import logging
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select

from . import config
from .db import Base, SessionLocal, add_missing_columns, engine
from .models import User
from .routers import auth, monitoring, notices, records, review, uploads, websites
from .security import hash_password
from .services import ai_worker, scheduler, visit_worker

log = logging.getLogger("uvicorn.error")
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_first_admin() -> None:
    with SessionLocal() as db:
        if db.scalar(select(User).limit(1)):
            return
        password = os.getenv("CP_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        db.add(User(username="admin", password_hash=hash_password(password), role="admin"))
        db.commit()
        if not os.getenv("CP_ADMIN_PASSWORD"):
            log.warning("First run. Login: admin / %s  (shown only once)", password)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(engine)
    add_missing_columns()
    create_first_admin()
    if config.AI_ENABLED:
        ai_worker.enqueue_status("pending")  # resume after a restart
    visit_worker.resume()
    stop = scheduler.start() if config.SCHEDULER_ENABLED else None
    yield
    if stop:
        stop.set()


app = FastAPI(title="Cyber Patrolling (Team B)", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(uploads.router)
app.include_router(records.router)
app.include_router(websites.router)
app.include_router(review.router)
app.include_router(notices.router)
app.include_router(monitoring.router)


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str) -> FileResponse:
    """Serve the built React app, so the demo needs only one process."""
    if path.startswith("api/") or not DIST.is_dir():
        raise HTTPException(404, "Not found")
    target = (DIST / path).resolve()
    if target.is_file() and target.is_relative_to(DIST):
        return FileResponse(target)
    return FileResponse(DIST / "index.html")
