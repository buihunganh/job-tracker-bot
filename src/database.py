"""Access the bot's jobs and keyword lists in Supabase."""

from datetime import datetime, timezone
from typing import TypedDict, cast

from supabase import Client, ClientOptions, create_client

from src import config
from src.scraper import Job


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
