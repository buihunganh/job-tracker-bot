"""Send job notifications through the Telegram Bot API."""

from html import escape

import requests

from src import config
from src.scraper import Job, normalize_url


def send_job(job: Job) -> None:
    """Send one notification and raise if Telegram does not confirm delivery."""
    token = config.TELEGRAM_BOT_TOKEN
    chat_id = config.TELEGRAM_CHAT_ID
    if not token or not chat_id:
        raise RuntimeError("Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID")

    url = job["url"]
    if not normalize_url(url):
        raise ValueError("URL tin tuyển dụng không hợp lệ")

    parts = (job["title"], job["company"], job["location"])
    details = " – ".join(part for part in parts if part)
    summary = f'[{job["source"]}] {details}'
    # Leave room under Telegram's 4096 limit even for multi-unit characters.
    if len(summary) > 2000:
        summary = summary[:1999] + "…"
    text = f'{escape(summary)}\n<a href="{escape(url)}">Xem tin tuyển dụng</a>'

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": text,
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
            },
            timeout=(5, 15),
            allow_redirects=False,
        )
    except requests.RequestException:
        # Requests errors can include the URL, which contains the bot token.
        raise RuntimeError("Không kết nối được với Telegram Bot API") from None

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError(f"Telegram trả phản hồi không hợp lệ (HTTP {response.status_code})") from None
    if response.status_code != 200 or not isinstance(result, dict) or result.get("ok") is not True:
        code = result.get("error_code") if isinstance(result, dict) else None
        status = code if isinstance(code, int) else response.status_code
        raise RuntimeError(f"Telegram từ chối gửi tin (mã {status})")
