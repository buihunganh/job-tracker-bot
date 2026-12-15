"""Collect public job listings and filter them with the user's keywords."""

import json
import logging
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from html import unescape
from typing import TypedDict
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from protego import Protego

log = logging.getLogger(__name__)
USER_AGENT = "job-tracker-bot"

VIECLAM24H = "https://vieclam24h.vn"
ITVIEC = "https://itviec.com"
CAREERLINK = "https://www.careerlink.vn"
WWR_FEED = "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"
REMOTE_OK_API = "https://remoteok.com/api"
JOBICY = "https://jobicy.com"
JOBICY_API = f"{JOBICY}/api/jobs?count=50&geo=anywhere,vietnam"
TRACKING_PARAMS = {"open_from", "search_id", "lab_feature"}
ITVIEC_SKILL_SLUGS = {".net": ".net", "c#": "csharp", "c++": "c++"}


class Job(TypedDict):
    url: str
    title: str
    company: str | None
    location: str | None
    source: str


def _clean(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return unicodedata.normalize("NFC", " ".join(value.split()))


def normalize_url(value: str) -> str:
    try:
        url = urlsplit(value.strip())
        if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
            return ""
    except ValueError:
        return ""

    params = [
        (key, parameter)
        for key, parameter in parse_qsl(url.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit(
        (url.scheme, url.netloc.lower(), url.path.rstrip("/") or "/", urlencode(params), "")
    )


def _make_job(
    source: str, url: object, title: object, company: object, location: object
) -> Job | None:
    link = normalize_url(url) if isinstance(url, str) else ""
    name = _clean(title)
    if not link or not name:
        return None
    return Job(
        url=link,
        title=name,
        company=_clean(company) or None,
        location=_clean(location) or None,
        source=source,
    )


def parse_vieclam24h(html: bytes) -> list[Job]:
    soup = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
    script = soup.select_one("script#__NEXT_DATA__")
    if script is None or script.string is None:
        raise ValueError("Missing Vieclam24h listing data")

    state = json.loads(script.string)["props"]["initialState"]
    rows = state["api"]["getJobList"]["data"]["items"]
    if not isinstance(rows, list):
        raise ValueError("Expected a Vieclam24h job list")
    location_data = state.get("AuLocation")
    province_rows = location_data.get("provinces") if isinstance(location_data, dict) else None
    if not isinstance(province_rows, list):
        province_rows = []
    provinces = {
        province["id"]: province["name"]
        for province in province_rows
        if isinstance(province, dict)
        and isinstance(province.get("id"), int)
        and isinstance(province.get("name"), str)
    }

    # Use the published job link. Its path includes the category and province.
    links = {}
    for anchor in soup.select('a[href*=".html"]'):
        href = anchor["href"]
        match = re.search(r"id(\d+)\.html(?:[?#]|$)", href)
        if match:
            links.setdefault(match[1], urljoin(VIECLAM24H, href))

    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        employer = row.get("employer_info")
        company = employer.get("name") if isinstance(employer, dict) else None
        province_ids = row.get("province_ids")
        if not isinstance(province_ids, list):
            province_ids = []
        locations = [
            provinces[province_id]
            for province_id in province_ids
            if isinstance(province_id, int) and province_id in provinces
        ]
        job = _make_job(
            "Vieclam24h",
            links.get(str(row.get("id"))),
            row.get("title"),
            company,
            ", ".join(dict.fromkeys(locations)),
        )
        if job:
            jobs.append(job)
    return jobs


def parse_itviec(html: bytes) -> list[Job]:
    soup = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
    jobs = []
    for card in soup.select("div.job-card"):
        link = card.select_one("h3 a[href]")
        if link is None:
            continue
        company = card.select_one('a[href^="/companies/"]:not(.logo-employer-card)')
        city = card.select_one('svg:has(use[href$="#map-pin"]) + div')
        job = _make_job(
            "ITviec",
            urljoin(ITVIEC, link["href"]),
            link.get_text(" ", strip=True),
            company.get_text(" ", strip=True) if company else None,
            city.get_text(" ", strip=True) if city else None,
        )
        if job:
            jobs.append(job)
    return jobs


def parse_careerlink(html: bytes) -> list[Job]:
    soup = BeautifulSoup(html, "html.parser", from_encoding="utf-8")
    jobs = []
    for card in soup.select('[data-testid="job-result-row"]'):
        link = card.select_one('a[data-split-view-job][href^="/tim-viec-lam/"]')
        if link is None:
            continue
        company = card.select_one('a[href^="/viec-lam-cua/"]')
        location = card.select_one("li:has(> svg.lucide-map-pin)")
        job = _make_job(
            "CareerLink",
            urljoin(CAREERLINK, link["href"]),
            link.get("title") or link.get_text(" ", strip=True),
            company.get_text(" ", strip=True) if company else None,
            location.get_text(" ", strip=True) if location else None,
        )
        if job:
            jobs.append(job)
    return jobs


def parse_wwr(xml: bytes) -> list[Job]:
    channel = ET.fromstring(xml).find("channel")
    if channel is None:
        raise ValueError("Expected a We Work Remotely RSS channel")

    jobs = []
    for item in channel.findall("item"):
        company, separator, title = (item.findtext("title") or "").partition(":")
        job = _make_job(
            "We Work Remotely",
            item.findtext("link"),
            title if separator else company,
            company if separator else None,
            item.findtext("region"),
        )
        if job:
            jobs.append(job)
    return jobs


def parse_remoteok(content: bytes) -> list[Job]:
    rows = json.loads(content)
    if not isinstance(rows, list):
        raise ValueError("Expected a Remote OK job list")

    jobs = []
    for row in rows:
        if not isinstance(row, dict) or "legal" in row:
            continue
        job = _make_job(
            "Remote OK",
            row.get("url"),
            row.get("position"),
            row.get("company"),
            row.get("location"),
        )
        if job:
            jobs.append(job)
    return jobs


def parse_jobicy(content: bytes) -> list[Job]:
    payload = json.loads(content)
    rows = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Expected a Jobicy job list")

    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        job = _make_job(
            "Jobicy",
            row.get("url"),
            unescape(_clean(row.get("jobTitle"))),
            unescape(_clean(row.get("companyName"))),
            row.get("jobGeo"),
        )
        if job:
            jobs.append(job)
    return jobs


def _fetch(session: requests.Session, url: str) -> requests.Response:
    response = session.get(url, timeout=(5, 15), allow_redirects=False)
    response.raise_for_status()
    if response.is_redirect:
        raise ValueError(f"Unexpected redirect from {url}")
    return response


def fetch_all(keywords: Iterable[str]) -> list[Job]:
    """Collect listings from public feeds and keyword search pages."""
    terms = dict.fromkeys(_clean(word).lower() for word in keywords)
    terms.pop("", None)
    slugs = []
    for word in terms:
        text = unicodedata.normalize("NFKD", word.replace("đ", "d"))
        ascii_text = text.encode("ascii", errors="ignore").decode("ascii")
        slug = ITVIEC_SKILL_SLUGS.get(word) or "-".join(re.findall(r"[a-z0-9]+", ascii_text))
        if slug:
            slugs.append(slug)

    careerlink_search = f"{CAREERLINK}/vieclam/tim-kiem-viec-lam"
    careerlink_urls = [
        f"{careerlink_search}?{urlencode({'keyword': word})}"
        for word in terms
    ]
    sources = (
        (VIECLAM24H, [f"{VIECLAM24H}/tim-kiem-viec-lam-nhanh"], parse_vieclam24h),
        (ITVIEC, [f"{ITVIEC}/it-jobs/{slug}" for slug in dict.fromkeys(slugs)], parse_itviec),
        (CAREERLINK, careerlink_urls, parse_careerlink),
        ("https://weworkremotely.com", [WWR_FEED], parse_wwr),
        ("https://remoteok.com", [REMOTE_OK_API], parse_remoteok),
        (JOBICY, [JOBICY_API], parse_jobicy),
    )
    jobs = {}
    with requests.Session() as session:
        session.headers["User-Agent"] = USER_AGENT
        for site, urls, parse in sources:
            if not urls:
                continue
            try:
                robots = Protego.parse(_fetch(session, f"{site}/robots.txt").text)
            except (requests.RequestException, ValueError) as error:
                log.warning("Skipping %s: robots.txt unavailable (%s)", site, error)
                continue
            delay = max(2, robots.crawl_delay(USER_AGENT) or 0)

            for index, url in enumerate(urls):
                if not robots.can_fetch(url, USER_AGENT):
                    log.warning("Skipping %s: blocked by robots.txt", url)
                    continue
                if index:
                    time.sleep(delay)
                try:
                    for job in parse(_fetch(session, url).content):
                        jobs.setdefault(job["url"], job)
                except requests.HTTPError as error:
                    status = error.response.status_code
                    if status != 404:
                        log.warning("Could not fetch %s: HTTP %s", url, status)
                    if status in (401, 403, 429):
                        break
                except (
                    requests.RequestException, ValueError, ET.ParseError, KeyError, TypeError
                ) as error:
                    log.warning("Could not read %s: %s", url, error)
    return list(jobs.values())


def _keyword_pattern(words: Iterable[str]) -> re.Pattern[str] | None:
    terms = list(dict.fromkeys(_clean(word).casefold() for word in words))
    escaped = [re.escape(term) for term in terms if term]
    if not escaped:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(escaped) + r")(?!\w)")


def filter_jobs(jobs: Iterable[Job], keywords: Iterable[str], exclude: Iterable[str]) -> list[Job]:
    """Match whole words in titles and apply exclusions to titles and locations."""
    include_pattern = _keyword_pattern(keywords)
    if include_pattern is None:
        return []
    exclude_pattern = _keyword_pattern(exclude)

    matches = []
    for job in jobs:
        title = _clean(job["title"]).casefold()
        location = _clean(job["location"]).casefold()
        if not include_pattern.search(title):
            continue
        if exclude_pattern and (exclude_pattern.search(title) or exclude_pattern.search(location)):
            continue
        matches.append(job)
    return matches
