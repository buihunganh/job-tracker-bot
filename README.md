# Job Tracker Bot

A bot that collects job postings from multiple job boards across all industries, filters them by your keywords, deduplicates them in Supabase (PostgreSQL), and sends new postings to Telegram. Keywords can be managed directly from Telegram.

## Features

- **Multiple sources**: Vieclam24h and ITviec (Vietnam), We Work Remotely and Remote OK (remote)
- **Keyword filtering**: match whole words or phrases in titles without case sensitivity, including Vietnamese diacritics. Exclusions also apply to locations, for example `only` in `US Only`.
- **Deduplication**: the bot stores each normalized URL once and skips notifications already recorded as sent
- **Fault tolerant**: if one source or keyword fails, the others keep running
- **Telegram commands**: `/add`, `/exclude`, `/remove`, `/list` to manage keywords instantly

## Architecture

```
Scheduled job (GitHub Actions, every 6 hours)
  scraper (4 sources) -> filter (keywords) -> database (Supabase, dedup) -> notifier (Telegram)
                              ^
                              | reads keywords
                     keywords table (Supabase)
                              ^
                              | writes keywords
Telegram commands -> Supabase Edge Function "telegram-bot" (webhook, always on)
```

| Part | Tech |
|---|---|
| Scraper, filter, notifier | Python (`requests`, `BeautifulSoup`, `xml.etree`) |
| Database | Supabase (PostgreSQL) |
| Telegram commands | Supabase Edge Function (TypeScript / Deno) |
| Scheduling | GitHub Actions (cron) |

## Telegram commands

| Command | Description |
|---|---|
| `/add <keyword>` | Add a keyword to search for |
| `/exclude <word>` | Skip postings containing this word |
| `/remove <word>` | Remove a keyword |
| `/list` | Show current keywords |

Only the owner's chat (`TELEGRAM_CHAT_ID`) can run commands.

## Status

- [x] Project setup, Supabase project, Telegram bot, GitHub Actions workflow
- [x] Scraper and keyword filter
- [x] Database (Supabase)
- [x] Telegram notifier
- [x] Main pipeline
- [ ] Telegram commands (Edge Function)

## Setup

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
cp .env.example .env         # then fill in your real keys
python -m src.main
```

Running the bot sends pending jobs to the configured Telegram chat. The bot records each delivery after Telegram confirms it. If Telegram accepts a message and the bot fails to record the delivery, a later run can send that message again.

## Scraper

Vieclam24h uses the first page of its public listings, and ITviec searches by keyword. We Work Remotely uses its Back-End Programming RSS feed, and Remote OK uses its public JSON API. The scraper checks `robots.txt` before fetching listings and keeps the original job links with tracking parameters removed.

## Database

The bot uses the existing `jobs` table with `url` as its primary key and `notified` defaulting to `false`. The migration under `supabase/migrations/` creates `keywords` with the initial include and exclude lists. The Python client uses a server-side Supabase key.

## Tests

```bash
python -m pytest
```
