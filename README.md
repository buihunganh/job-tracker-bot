# Job Tracker Bot

A bot that automatically scrapes job postings, deduplicates them via Supabase, and sends notifications about new postings to Telegram. Runs on a schedule with GitHub Actions.

## Architecture

```
GitHub Actions (cron) -> scraper -> database (Supabase, deduplication) -> notifier (Telegram)
```

## Setup

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
cp .env.example .env         # then fill in your real keys
python -m src.main
```

## Tests

```bash
pytest
```
