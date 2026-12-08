# Job Tracker Bot

Bot tự động cào tin tuyển dụng, lọc trùng qua Supabase và gửi thông báo tin mới qua Telegram. Chạy định kỳ bằng GitHub Actions.

## Kiến trúc

```
GitHub Actions (cron) -> scraper -> database (Supabase, lọc trùng) -> notifier (Telegram)
```

## Cài đặt

```bash
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
cp .env.example .env         # rồi điền key thật
python -m src.main
```

## Test

```bash
pytest
```
