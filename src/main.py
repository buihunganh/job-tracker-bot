"""Điểm chạy chính (Entry point), điều phối toàn bộ luồng."""
from src import config


def main() -> None:
    config.validate()
    # TODO: scraper -> database (lọc trùng) -> notifier


if __name__ == "__main__":
    main()
