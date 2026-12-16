# Job Tracker Bot

A Python bot that collects job postings, filters them using keywords stored in Supabase, and sends new matches to Telegram. It stores each normalized URL once and skips notifications already recorded as sent.

## Telegram dashboard

Open the bot in a private chat and send `/start` to subscribe. Each account has its own keywords and delivery history. Send `/dashboard` to see your jobs, or `/stop` to pause delivery.

Open **Tin gần đây → Lọc tin** to combine title, source, and location filters for sent jobs. **Xem thêm** keeps the active filters when you open the next page, and **Xóa bộ lọc** returns to the full history.

Under **Quản lý từ khóa**, use the add buttons and reply with a keyword, or tap **Xóa từ khóa** and select an entry from the list. The command shortcuts below also work.


| Command           | Action                                               |
| ----------------- | ---------------------------------------------------- |
| `/start`          | Register or resume notifications                     |
| `/stop`           | Pause notifications                                  |
| `/dashboard`      | Show your totals for sent and pending jobs           |
| `/recent`         | Show recent jobs with links to the original listings |
| `/list`           | Show the include and exclude keyword lists           |
| `/add kế toán`    | Add an include keyword                               |
| `/exclude senior` | Add an exclude keyword                               |
| `/remove senior`  | Remove a word from both keyword lists                |


The Supabase Edge Function checks the webhook secret and calls FastAPI with the verified sender's ID for keyword operations. Keyword changes take effect on the next scheduled run.

## Verified demo

On December 15, 2026, both GitHub Actions runs collected 146 listings and found 11 matches.


| GitHub Actions run                                                                   | Listings collected | Matches | New records | Telegram notifications |
| ------------------------------------------------------------------------------------ | ------------------: | -------: | -----------: | ----------------------: |
| [First run](https://github.com/buihunganh/job-tracker-bot/actions/runs/49484833171)  | 146                | 11      | 11          | 11                     |
| [Repeat run](https://github.com/buihunganh/job-tracker-bot/actions/runs/49485313995) | 146                | 11      | 0           | 0                      |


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
Supabase Cron (every 3 hours at minute 17 UTC)
  -> GitHub Actions (also available via Run workflow)
  -> Collect listings once using all subscribers' search terms
  -> Filter listings and queue deliveries per subscriber
  -> Send pending jobs to each subscriber's Telegram chat
  -> Mark confirmed deliveries as sent

Telegram webhook -> Supabase Edge Function -> Manage subscriptions and list recent jobs
                                          -> FastAPI on Vercel -> Delivery counts and keyword CRUD
```

The schedule in `supabase/cron/dispatch-job-tracker.sql` triggers GitHub Actions directly and reads `job_tracker_github_token` from Supabase Vault. The GitHub fine-grained token needs `Actions: Read and write` access to this repository.

## Sources


| Source           | How listings are collected                                                   |
| ---------------- | ---------------------------------------------------------------------------- |
| Vieclam24h       | First page of the public listings, filtered locally                          |
| ITviec           | Public search results for each keyword                                       |
| CareerLink       | First page of public Vietnamese search results for each keyword              |
| We Work Remotely | Back-End Programming RSS feed                                                |
| Remote OK        | Public JSON API                                                              |
| Jobicy           | Public JSON API queried with the `anywhere` and `vietnam` geographic filters |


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


| Table            | Required schema                                                                                                                                                                                                                                          |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `jobs`           | `url` as the text primary key, required text fields `title` and `source`, nullable text fields `company` and `location`, a non-null `notified` boolean defaulting to `false`, and a non-null `created_at` timestamp with time zone defaulting to `now()` |
| `keywords`       | Original keyword list used for the one-time import                                                                                                                                                                                                       |
| `subscribers`    | Telegram account, private chat, and subscription status                                                                                                                                                                                                  |
| `user_keywords`  | Include and exclude keywords scoped to a subscriber                                                                                                                                                                                                      |
| `job_deliveries` | One delivery per subscriber and job URL, with the recorded send time                                                                                                                                                                                     |


Create the `jobs` table before applying the migrations in `supabase/migrations/`. The new tables are writable only through the trusted backend. Keep the server-side Supabase key in `.env` locally or in GitHub Actions secrets.

## FastAPI

Test the deployed API in [Swagger UI on Vercel](https://job-tracker-bot-umber.vercel.app/docs) or Postman. Vercel runs the FastAPI app in `app.py` and installs its dependencies from `requirements.txt`.

To run locally, install the requirements and set `SUPABASE_URL`, `SUPABASE_KEY`, and `JOB_TRACKER_API_KEY` in `.env`. Vercel uses the same variable names in its project environment settings.

```powershell
.\venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open [local Swagger UI](http://127.0.0.1:8000/docs) and click **Authorize**. Paste the value of `JOB_TRACKER_API_KEY` to call `/jobs` and `/stats`. In Postman, choose **Bearer Token** and use the same value. Keep the key private.


| Endpoint     | Behavior                                                                                                                                                                                                                                      |
| ------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /`      | Returns the API health status without authentication.                                                                                                                                                                                         |
| `GET /jobs`  | Lists stored jobs, newest first. Use `q` for title text, `source` for the exact source name, and `location` for location text. `limit` defaults to 20 and accepts up to 100. Use the response's `next_offset` as the next request's `offset`. |
| `GET /stats` | Returns `jobs`, `jobs_by_source`, `deliveries_sent`, and `deliveries_pending`. Delivery counts cover all subscribers.                                                                                                                         |


For example, request `GET http://127.0.0.1:8000/jobs?source=CareerLink&limit=20`.

### Telegram integration

The Edge Function verifies the webhook and looks up the subscriber before forwarding the Telegram sender ID to FastAPI. Keyword CRUD routes are under `/internal/telegram/users/{user_id}/keywords` and use the **TelegramBackendKey** authorization scheme in Swagger.


| Method and path                                          | Behavior                                                                                                                            |
| -------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `GET /internal/telegram/users/{user_id}/delivery-counts` | **Tổng quan** and `/dashboard` show sent and pending counts.                                                                        |
| `GET .../keywords`                                       | **Quản lý từ khóa** and `/list` show the first 15 keywords in each group and the group totals.                                      |
| `GET .../keywords/items`                                 | Lists keywords with `limit` and `offset`. Use the returned `next_offset` to load the next page.                                     |
| `POST .../keywords`                                      | Adds a keyword with a JSON body containing `word` and `kind` (`include` or `exclude`). The response reports whether it was created. |
| `PUT .../keywords?word=python&kind=include`              | Replaces the specified keyword. Send the new `word` and `kind` in the JSON body. A duplicate replacement returns `409`.             |
| `DELETE .../keywords?word=python&kind=include`           | Deletes the specified keyword. Omit `kind` to delete the word from both groups, as `/remove` does.                                  |


For local testing, set `TELEGRAM_BACKEND_API_KEY` in `.env`. To test in Swagger, use this same key under **TelegramBackendKey** and enter your Telegram user ID. Keep this key private and use it only from trusted tools.

Set `TELEGRAM_BACKEND_API_KEY` to the same dedicated secret in Vercel and in the Supabase Edge Function. Set `TELEGRAM_BACKEND_URL` in Supabase to the FastAPI production origin, `https://job-tracker-bot-umber.vercel.app`. Apply the database migration, then deploy and verify FastAPI before deploying the updated Edge Function.