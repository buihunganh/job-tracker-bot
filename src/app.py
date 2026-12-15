"""HTTP API for the job tracker."""

import os
import unicodedata
from functools import lru_cache
from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from httpx import RequestError
from postgrest.exceptions import APIError
from pydantic import BaseModel, Field, field_validator

from src import database

app = FastAPI(title="Job Tracker API")
bearer = HTTPBearer(auto_error=False, scheme_name="JobTrackerKey")
telegram_bearer = HTTPBearer(auto_error=False, scheme_name="TelegramBackendKey")
Search = Annotated[str | None, Query(min_length=1, max_length=100, pattern=r"^[^\x00]+$")]
TelegramUserId = Annotated[int, Path(gt=0, le=2**53 - 1)]
BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
KeywordWord = Annotated[str, Query(min_length=1, max_length=50, pattern=r"^[^\x00]+$")]
KEYWORDS_PATH = "/internal/telegram/users/{user_id}/keywords"
FAVORITES_PATH = "/internal/telegram/users/{user_id}/favorites"


class KeywordInput(BaseModel):
    word: str = Field(min_length=1, max_length=50, pattern=r"^[^\x00]+$")
    kind: database.KeywordKind

    @field_validator("word", mode="before")
    @classmethod
    def normalize_word(cls, value: object) -> object:
        if isinstance(value, str):
            return unicodedata.normalize("NFC", " ".join(value.split()).lower())
        return value


def check_key(credentials: HTTPAuthorizationCredentials | None, variable: str) -> None:
    key = os.getenv(variable)
    if not key:
        raise HTTPException(status_code=503, detail="API key is not configured")
    if credentials is None or not compare_digest(credentials.credentials.encode(), key.encode()):
        raise HTTPException(
            status_code=401, detail="Invalid API key", headers={"WWW-Authenticate": "Bearer"}
        )


def require_access(credentials: BearerCredentials) -> None:
    check_key(credentials, "JOB_TRACKER_API_KEY")


def require_telegram_access(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(telegram_bearer)],
    response: Response,
) -> None:
    check_key(credentials, "TELEGRAM_BACKEND_API_KEY")
    response.headers["Cache-Control"] = "no-store"


@lru_cache(maxsize=1)
def get_client():
    return database.connect()


@app.exception_handler(APIError)
@app.exception_handler(RequestError)
async def supabase_error(_request: Request, error: Exception):
    if isinstance(error, APIError):
        if error.code == "23505":
            return JSONResponse(status_code=409, content={"detail": "Keyword already exists"})
        if error.code == "23503":
            return JSONResponse(status_code=404, content={"detail": "Subscriber not found"})
    return JSONResponse(status_code=502, content={"detail": "Supabase request failed"})


@app.get("/")
def health():
    return {"service": "job-tracker-api", "status": "ok"}


@app.get("/jobs", dependencies=[Depends(require_access)])
def list_jobs(
    q: Search = None,
    source: Search = None,
    location: Search = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
):
    rows = database.search_jobs(
        get_client(), q=q, source=source, location=location, offset=offset, limit=limit + 1
    )
    return {
        "items": rows[:limit],
        "limit": limit,
        "offset": offset,
        "next_offset": offset + limit if len(rows) > limit else None,
    }


@app.get("/stats", dependencies=[Depends(require_access)])
def stats():
    return database.get_job_stats(get_client())


@app.get(
    "/internal/telegram/users/{user_id}/delivery-counts",
    dependencies=[Depends(require_telegram_access)],
    include_in_schema=False,
)
def telegram_delivery_counts(user_id: TelegramUserId):
    return database.get_delivery_counts(get_client(), user_id=user_id)


@app.get(
    "/internal/telegram/users/{user_id}/sent-jobs",
    dependencies=[Depends(require_telegram_access)],
    tags=["Telegram history"],
)
def list_telegram_sent_jobs(
    user_id: TelegramUserId,
    title: Search = None,
    source: Search = None,
    location: Search = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2_147_483_547)] = 0,
):
    """List this subscriber's delivered jobs, newest first."""
    items = database.search_sent_jobs(
        get_client(), user_id, title=title, source=source, location=location, offset=offset, limit=limit + 1
    )
    return {"items": items[:limit], "next_offset": offset + limit if len(items) > limit else None}


@app.get(FAVORITES_PATH, dependencies=[Depends(require_telegram_access)], tags=["Telegram favorites"])
def list_telegram_favorites(
    user_id: TelegramUserId,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2_147_483_547)] = 0,
):
    """List the subscriber's saved jobs, most recently saved first."""
    items = database.list_favorite_jobs(get_client(), user_id, offset=offset, limit=limit + 1)
    return {"items": items[:limit], "next_offset": offset + limit if len(items) > limit else None}


@app.put(
    FAVORITES_PATH + "/{delivery_id}",
    dependencies=[Depends(require_telegram_access)],
    tags=["Telegram favorites"],
)
def save_telegram_favorite(user_id: TelegramUserId, delivery_id: UUID):
    """Save one of the subscriber's delivered jobs."""
    if not database.set_favorite_job(get_client(), user_id, str(delivery_id), saved=True):
        raise HTTPException(status_code=404, detail="Delivered job not found")
    return {"saved": True}


@app.delete(
    FAVORITES_PATH + "/{delivery_id}",
    dependencies=[Depends(require_telegram_access)],
    tags=["Telegram favorites"],
)
def remove_telegram_favorite(user_id: TelegramUserId, delivery_id: UUID):
    """Remove the favorite from a delivered job."""
    if not database.set_favorite_job(get_client(), user_id, str(delivery_id), saved=False):
        raise HTTPException(status_code=404, detail="Delivered job not found")
    return {"saved": False}


@app.get(
    KEYWORDS_PATH,
    dependencies=[Depends(require_telegram_access)],
    tags=["Telegram keywords"],
)
def telegram_keywords(user_id: TelegramUserId):
    """Preview the first 15 keywords and the total in each group."""
    return database.get_keyword_preview(get_client(), user_id)


@app.get(
    KEYWORDS_PATH + "/items",
    dependencies=[Depends(require_telegram_access)],
    tags=["Telegram keywords"],
)
def list_telegram_keywords(
    user_id: TelegramUserId,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=2_147_483_547)] = 0,
):
    items = database.list_keyword_items(get_client(), user_id, offset=offset, limit=limit + 1)
    return {"items": items[:limit], "next_offset": offset + limit if len(items) > limit else None}


@app.post(KEYWORDS_PATH, dependencies=[Depends(require_telegram_access)], tags=["Telegram keywords"])
def create_telegram_keyword(user_id: TelegramUserId, keyword: KeywordInput):
    """Add a keyword. Repeating the request leaves the existing keyword in place."""
    created = database.create_keyword(get_client(), user_id, keyword.word, keyword.kind)
    return {"created": created, "word": keyword.word, "kind": keyword.kind}


@app.put(KEYWORDS_PATH, dependencies=[Depends(require_telegram_access)], tags=["Telegram keywords"])
def update_telegram_keyword(
    user_id: TelegramUserId,
    word: KeywordWord,
    kind: database.KeywordKind,
    replacement: KeywordInput,
):
    """Replace the keyword identified by its current word and kind."""
    updated = database.update_keyword(
        get_client(), user_id, word, kind, replacement.word, replacement.kind
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Keyword not found")
    return updated


@app.delete(KEYWORDS_PATH, dependencies=[Depends(require_telegram_access)], tags=["Telegram keywords"])
def delete_telegram_keyword(
    user_id: TelegramUserId, word: KeywordWord, kind: database.KeywordKind | None = None
):
    """Delete one keyword, or both kinds of the exact word if kind is omitted."""
    return {"deleted": database.delete_keywords(get_client(), user_id, word, kind)}
