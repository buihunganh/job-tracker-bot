"""Điểm chạy chính (Entry point), điều phối toàn bộ luồng."""

import logging
import time

from src import config, database, notifier, scraper

log = logging.getLogger(__name__)


def main() -> None:
    config.validate()
    client = database.connect()
    owner_chat_id = int(config.TELEGRAM_CHAT_ID or "")
    if database.import_owner_history(client, owner_chat_id):
        log.info("Đã chuyển từ khóa và lịch sử gửi của tài khoản hiện tại")

    subscribers = database.get_subscribers(client)
    preferences = {
        user["telegram_user_id"]: database.get_keywords(client, user["telegram_user_id"])
        for user in subscribers
    }
    search_words = list(dict.fromkeys(
        word for include, _ in preferences.values() for word in include
    ))
    jobs = scraper.fetch_all(search_words) if search_words else []
    matched_jobs: dict[str, scraper.Job] = {}
    deliveries: list[database.Delivery] = []
    for user_id, (include, exclude) in preferences.items():
        for job in scraper.filter_jobs(jobs, include, exclude):
            matched_jobs[job["url"]] = job
            deliveries.append({"telegram_user_id": user_id, "job_url": job["url"]})

    queued = database.queue_jobs(client, list(matched_jobs.values()), deliveries)
    log.info("Lấy %d tin cho %d tài khoản, xếp %d lượt gửi mới", len(jobs), len(subscribers), queued)

    attempted = 0
    sent = 0
    failed = 0
    try:
        for user in subscribers:
            user_id = user["telegram_user_id"]
            for job in database.get_pending_jobs(client, user_id):
                if attempted:
                    time.sleep(1)
                attempted += 1
                try:
                    notifier.send_job(job, user["telegram_chat_id"])
                except RuntimeError as error:
                    failed += 1
                    log.warning("Giữ lại tin chưa gửi cho một tài khoản (%s)", error)
                    break
                database.mark_sent(client, user_id, job["url"])
                sent += 1
    finally:
        log.info("Đã xác nhận gửi %d/%d tin, lỗi gửi %d", sent, attempted, failed)
    if failed:
        raise RuntimeError("Một số tin vẫn đang chờ gửi lại")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
