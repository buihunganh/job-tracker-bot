"""Access the bot's jobs and keyword lists in Supabase."""

from typing import cast

from supabase import Client, ClientOptions, create_client

from src import config
from src.scraper import Job


def connect() -> Client:
    if not config.SUPABASE_URL or not config.SUPABASE_KEY:
        raise RuntimeError("Thiếu SUPABASE_URL hoặc SUPABASE_KEY")
    return create_client(
        config.SUPABASE_URL,
        config.SUPABASE_KEY,
        options=ClientOptions(postgrest_client_timeout=15),
    )


def get_keywords(client: Client) -> tuple[list[str], list[str]]:
    words: dict[str, list[str]] = {"include": [], "exclude": []}
    offset = 0
    while True:
        rows = (
            client.table("keywords")
            .select("word,kind")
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


def save_jobs(client: Client, jobs: list[Job]) -> int:
    """Insert new jobs and return how many rows were inserted."""
    if not jobs:
        return 0
    result = (
        client.table("jobs")
        .upsert(
            jobs,
            on_conflict="url",
            ignore_duplicates=True,
            default_to_null=False,
            count="exact",
            returning="minimal",
        )
        .execute()
    )
    return result.count if result.count is not None else 0


def get_unnotified(client: Client) -> list[Job]:
    jobs: list[Job] = []
    while True:
        query = (
            client.table("jobs")
            .select("url,title,company,location,source")
            .eq("notified", False)
            .order("url")
            .limit(1000)
        )
        if jobs:
            query = query.gt("url", jobs[-1]["url"])
        rows = cast(list[Job], query.execute().data)
        if not rows:
            return jobs
        jobs.extend(rows)


def mark_notified(client: Client, url: str) -> None:
    (
        client.table("jobs")
        .update({"notified": True}, returning="minimal")
        .eq("url", url)
        .eq("notified", False)
        .execute()
    )
