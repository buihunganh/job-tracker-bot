"""Access the bot's jobs and keyword lists in Supabase."""

import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Literal, TypedDict, cast

from supabase import Client, ClientOptions, create_client

from src import config
from src.scraper import Job

KeywordKind = Literal["include", "exclude"]


class Keyword(TypedDict):
    word: str
    kind: KeywordKind


class Subscriber(TypedDict):
    telegram_user_id: int
    telegram_chat_id: int


class Delivery(TypedDict):
    telegram_user_id: int
    job_url: str


def connect() -> Client:
    if not config.SUPABASE_URL or not config.SUPABASE_KEY:
        raise RuntimeError("Thiếu SUPABASE_URL hoặc SUPABASE_KEY")
    return create_client(
        config.SUPABASE_URL,
        config.SUPABASE_KEY,
        options=ClientOptions(postgrest_client_timeout=15),
    )


def get_subscribers(client: Client) -> list[Subscriber]:
    subscribers: list[Subscriber] = []
    while True:
        query = (
            client.table("subscribers")
            .select("telegram_user_id,telegram_chat_id")
            .eq("active", True)
            .order("telegram_user_id")
            .limit(1000)
        )
        if subscribers:
            query = query.gt("telegram_user_id", subscribers[-1]["telegram_user_id"])
        rows = cast(list[Subscriber], query.execute().data)
        if not rows:
            return subscribers
        subscribers.extend(rows)


def import_owner_history(client: Client, chat_id: int) -> bool:
    return client.rpc("import_telegram_owner", {"p_chat_id": chat_id}).execute().data


def get_keywords(client: Client, user_id: int) -> tuple[list[str], list[str]]:
    words: dict[str, list[str]] = {"include": [], "exclude": []}
    offset = 0
    while True:
        rows = (
            client.table("user_keywords")
            .select("word,kind")
            .eq("telegram_user_id", user_id)
            .order("word")
            .order("kind")
            .range(offset, offset + 999)
            .execute()
            .data
        )
        if not rows:
            return words["include"], words["exclude"]
        for row in rows:
            words[row["kind"]].append(row["word"])
        offset += len(rows)


def get_keyword_preview(client: Client, user_id: int) -> dict:
    groups = {}
    for kind in ("include", "exclude"):
        result = (
            client.table("user_keywords").select("word", count="exact")
            .eq("telegram_user_id", user_id)
            .eq("kind", kind)
            .order("word")
            .limit(15)
            .execute()
        )
        if result.count is None:
            raise RuntimeError("Supabase did not return the keyword count")
        groups[kind] = {"words": [row["word"] for row in result.data], "total": result.count}
    return groups


def list_keyword_items(client: Client, user_id: int, *, offset: int, limit: int) -> list[Keyword]:
    return (
        client.table("user_keywords").select("word,kind")
        .eq("telegram_user_id", user_id)
        .order("word").order("kind")
        .range(offset, offset + limit - 1)
        .execute().data
    )


def create_keyword(client: Client, user_id: int, word: str, kind: KeywordKind) -> bool:
    result = (
        client.table("user_keywords").upsert(
            {"telegram_user_id": user_id, "word": word, "kind": kind},
            on_conflict="telegram_user_id,word,kind",
            ignore_duplicates=True,
        )
        .execute()
    )
    return bool(result.data)


def update_keyword(
    client: Client,
    user_id: int,
    word: str,
    kind: KeywordKind,
    new_word: str,
    new_kind: KeywordKind,
) -> Keyword | None:
    result = (
        client.table("user_keywords").update({"word": new_word, "kind": new_kind})
        .eq("telegram_user_id", user_id)
        .eq("word", word)
        .eq("kind", kind)
        .select("word,kind")
        .execute()
    )
    return result.data[0] if result.data else None


def delete_keywords(client: Client, user_id: int, word: str, kind: KeywordKind | None) -> int:
    query = client.table("user_keywords").delete().eq("telegram_user_id", user_id).eq("word", word)
    if kind is not None:
        query = query.eq("kind", kind)
    return len(query.select("word").execute().data)


def queue_jobs(client: Client, jobs: list[Job], deliveries: list[Delivery]) -> int:
    if not deliveries:
        return 0
    return client.rpc(
        "queue_job_deliveries", {"p_jobs": jobs, "p_deliveries": deliveries}
    ).execute().data


def get_pending_jobs(client: Client, user_id: int) -> list[Job]:
    jobs: list[Job] = []
    while True:
        query = (
            client.table("job_deliveries")
            .select("jobs!inner(url,title,company,location,source),subscribers!inner(active)")
            .eq("telegram_user_id", user_id)
            .eq("subscribers.active", True)
            .is_("sent_at", None)
            .order("job_url")
            .limit(1000)
        )
        if jobs:
            query = query.gt("job_url", jobs[-1]["url"])
        rows = query.execute().data
        if not rows:
            return jobs
        jobs.extend(cast(Job, row["jobs"]) for row in rows)


def mark_sent(client: Client, user_id: int, url: str) -> None:
    (
        client.table("job_deliveries")
        .update({"sent_at": datetime.now(timezone.utc).isoformat()}, returning="minimal")
        .eq("telegram_user_id", user_id)
        .eq("job_url", url)
        .is_("sent_at", None)
        .execute()
    )


def search_jobs(
    client: Client,
    *,
    q: str | None,
    source: str | None,
    location: str | None,
    offset: int,
    limit: int,
) -> list[dict[str, object]]:
    query = client.table("jobs").select(
        "url,title,company,location,source,created_at"
    )
    if source is not None:
        query = query.eq("source", source)
    for column, term in (("title", q), ("location", location)):
        if term is not None:
            # imatch is case-insensitive. Escape input so C++ and other terms stay literal.
            pattern = re.escape(unicodedata.normalize("NFC", term))
            query = query.filter(column, "imatch", pattern)
    return (
        query.order("created_at", desc=True)
        .order("url")
        .range(offset, offset + limit - 1)
        .execute()
        .data
    )


def _sent_jobs_query(client: Client, user_id: int):
    return (
        client.table("job_deliveries")
        .select("id,sent_at,saved_at,jobs!inner(url,title,company,location,source)")
        .eq("telegram_user_id", user_id)
        .not_.is_("sent_at", None)
    )


def _delivery_items(rows: list[dict]) -> list[dict[str, object]]:
    return [
        {"id": row["id"], "sent_at": row["sent_at"], "saved_at": row["saved_at"], **row["jobs"]}
        for row in rows
    ]


def search_sent_jobs(
    client: Client,
    user_id: int,
    *,
    title: str | None,
    source: str | None,
    location: str | None,
    offset: int,
    limit: int,
) -> list[dict[str, object]]:
    query = _sent_jobs_query(client, user_id)
    for column, term in (("title", title), ("source", source), ("location", location)):
        if term is not None:
            pattern = re.escape(unicodedata.normalize("NFC", term))
            query = query.filter(f"jobs.{column}", "imatch", f"^{pattern}$" if column == "source" else pattern)
    rows = query.order("sent_at", desc=True).order("job_url").range(offset, offset + limit - 1).execute().data
    return _delivery_items(rows)


def list_favorite_jobs(client: Client, user_id: int, *, offset: int, limit: int):
    rows = (
        _sent_jobs_query(client, user_id).not_.is_("saved_at", None)
        .order("saved_at", desc=True)
        .order("id")
        .range(offset, offset + limit - 1)
        .execute().data
    )
    return _delivery_items(rows)


def set_favorite_job(client: Client, user_id: int, delivery_id: str, *, saved: bool) -> bool:
    saved_at = datetime.now(timezone.utc).isoformat() if saved else None
    query = (
        client.table("job_deliveries").update({"saved_at": saved_at})
        .eq("telegram_user_id", user_id)
        .eq("id", delivery_id)
        .not_.is_("sent_at", None)
    )
    if saved:
        # Retrying a save preserves the original position in the favorites list.
        query = query.is_("saved_at", None)
    if query.select("id").execute().data:
        return True
    return saved and bool(
        client.table("job_deliveries").select("id")
        .eq("telegram_user_id", user_id)
        .eq("id", delivery_id)
        .not_.is_("sent_at", None)
        .execute().data
    )


def get_delivery_counts(client: Client, *, user_id: int | None = None) -> dict[str, int]:
    counts = {}
    for state in ("deliveries_sent", "deliveries_pending"):
        query = client.table("job_deliveries").select("job_url", head=True, count="exact")
        if user_id is not None:
            query = query.eq("telegram_user_id", user_id)
        if state == "deliveries_sent":
            query = query.not_.is_("sent_at", None)
        else:
            query = query.is_("sent_at", None)
        count = query.execute().count
        if count is None:
            raise RuntimeError("Supabase did not return the delivery count")
        counts[state] = count
    return counts


def get_job_stats(client: Client) -> dict[str, object]:
    by_source: Counter[str] = Counter()
    last_url = None
    while True:
        query = client.table("jobs").select("url,source").order("url").limit(1000)
        if last_url is not None:
            query = query.gt("url", last_url)
        rows = query.execute().data
        if not rows:
            break
        for row in rows:
            by_source[row["source"]] += 1
        last_url = rows[-1]["url"]

    return {
        "jobs": by_source.total(),
        "jobs_by_source": dict(by_source),
        **get_delivery_counts(client),
    }
