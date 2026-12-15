"""Điểm chạy chính (Entry point), điều phối toàn bộ luồng."""

import logging
import time

from src import config, database, notifier, scraper

log = logging.getLogger(__name__)


def main() -> None:
    config.validate()
    client = database.connect()
    include, exclude = database.get_keywords(client)
    jobs = scraper.fetch_all(include) if include else []
    matches = scraper.filter_jobs(jobs, include, exclude)
    inserted = database.save_jobs(client, matches)
    pending = database.get_unnotified(client)
    log.info(
        "Lấy được %d tin, lọc còn %d, lưu mới %d, chờ gửi %d",
        len(jobs), len(matches), inserted, len(pending),
    )

    sent = 0
    try:
        for index, job in enumerate(pending):
            if index:
                time.sleep(1)
            notifier.send_job(job)
            database.mark_notified(client, job["url"])
            sent += 1
    finally:
        log.info("Đã xác nhận gửi và lưu trạng thái cho %d/%d tin", sent, len(pending))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
