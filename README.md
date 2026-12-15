# Job Tracker Bot

A Python bot that collects job postings, filters them using keywords stored in Supabase, and sends new matches to Telegram. It stores each normalized URL once and skips notifications already recorded as sent.

## Telegram dashboard

Open the bot in a private chat and send `/start` to subscribe. Each account has its own keywords and delivery history. Send `/dashboard` to see your jobs, or `/stop` to pause delivery.

Under **Quản lý từ khóa**, use the add buttons and reply with a keyword, or tap **Xóa từ khóa** and select an entry from the list. The command shortcuts below also work.

| Command | Action |
|---|---|
| `/start` | Register or resume notifications |
| `/stop` | Pause notifications |
| `/dashboard` | Show your totals for sent and pending jobs |
| `/recent` | Show recent jobs with links to the original listings |
| `/list` | Show the include and exclude keyword lists |
| `/add kế toán` | Add an include keyword |
| `/exclude senior` | Add an exclude keyword |
| `/remove senior` | Remove a word from both keyword lists |

The Supabase Edge Function checks the webhook secret and uses the Telegram sender ID to scope each command to that account. Keyword changes take effect on the next scheduled run.

## Verified demo

On December 15, 2026, both GitHub Actions runs collected 146 listings and found 11 matches.

| GitHub Actions run | Listings collected | Matches | New records | Telegram notifications |
|---|---:|---:|---:|---:|
| [First run](https://github.com/buihunganh/job-tracker-bot/actions/runs/49484833171) | 146 | 11 | 11 | 11 |
| [Repeat run](https://github.com/buihunganh/job-tracker-bot/actions/runs/49485313995) | 146 | 11 | 0 | 0 |

Telegram delivered this notification in the first run.

> [We Work Remotely] Backend Engineer, Developer & End-user Experience Platform – Stripe – Anywhere in the World
>
> [Xem tin tuyển dụng](https://weworkremotely.com/remote-jobs/stripe-backend-engineer-developer-end-user-experience-platform)

## Features

- Match whole words or phrases in job titles without case sensitivity, including Vietnamese diacritics. Exclusions also apply to locations, so `only` can exclude `US Only`.
- Check `robots.txt` before fetching listings and continue with available sources if a source fails.
- Record delivery after Telegram confirms it. If Telegram accepts a message and recording the delivery fails, a later run can send it again.

## Architecture

```text
GitHub Actions (every 2 hours, or manually)
  -> Collect listings once using all subscribers' search terms
  -> Filter listings and queue deliveries per subscriber
  -> Send pending jobs to each subscriber's Telegram chat
  -> Mark confirmed deliveries as sent

Telegram dashboard -> Supabase Edge Function -> Read jobs and manage keywords
```

## Sources

| Source | How listings are collected |
|---|---|
| Vieclam24h | First page of the public listings, filtered locally |
| ITviec | Public search results for each keyword |
| CareerLink | First page of public Vietnamese search results for each keyword |
| We Work Remotely | Back-End Programming RSS feed |
| Remote OK | Public JSON API |
| Jobicy | Public JSON API queried with the `anywhere` and `vietnam` geographic filters |

In both demo runs, Vieclam24h returned HTTP 403 for `robots.txt` and ITviec returned HTTP 403 for a keyword search. The bot skipped both sources and completed the runs using We Work Remotely and Remote OK. [Workflow log](https://github.com/buihunganh/job-tracker-bot/actions/runs/49485313995)

## Run locally

Use Python 3.11 or later. For a new checkout on Windows, run these commands in PowerShell.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Fill in `SUPABASE_URL`, `SUPABASE_KEY`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_CHAT_ID` in `.env`. Set up the database below and apply the migrations. `TELEGRAM_CHAT_ID` identifies the existing account whose keywords and delivery history are imported on the first run. Running the bot sends pending jobs to active subscribers.

```powershell
.\venv\Scripts\python.exe -m src.main
```

To run on GitHub, set the same four values as repository secrets, then select **Actions → Run Job Tracker Bot → Run workflow**.

## Database

| Table | Required schema |
|---|---|
| `jobs` | `url` as the text primary key, required text fields `title` and `source`, nullable text fields `company` and `location`, a non-null `notified` boolean defaulting to `false`, and a non-null `created_at` timestamp with time zone defaulting to `now()` |
| `keywords` | Original keyword list used for the one-time import |
| `subscribers` | Telegram account, private chat, and subscription status |
| `user_keywords` | Include and exclude keywords scoped to a subscriber |
| `job_deliveries` | One delivery per subscriber and job URL, with the recorded send time |

Create the `jobs` table before applying the migrations in `supabase/migrations/`. The new tables are writable only through the trusted backend. Keep the server-side Supabase key in `.env` locally or in GitHub Actions secrets.

## Tests

Run the Python scraper tests.

```powershell
.\venv\Scripts\python.exe -m pytest
```

Run the webhook tests using Deno.

```powershell
deno test --lock=supabase/functions/telegram-bot/deno.lock supabase/functions/telegram-bot/handler_test.ts
```

## Planned work

- Add source-specific scraper tests.
