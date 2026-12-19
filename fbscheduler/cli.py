"""Dòng lệnh: validate (chỉ kiểm tra) và schedule (hẹn giờ đăng)."""

import argparse
import os
import sys

from .config import ConfigError, load_env_file, load_posts, load_settings, missing_tokens
from .graph import GraphClient
from .scheduler import Ledger, run

EXIT_OK, EXIT_FAILED, EXIT_INVALID = 0, 1, 2


def _safe_output():
    """Khi in ra file hoặc ống dẫn, Windows dùng bảng mã cũ và làm hỏng chữ có dấu; ép UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            options = {"errors": "replace"}
            if not stream.isatty():
                options["encoding"] = "utf-8"
            stream.reconfigure(**options)


def main(argv=None, environ=None, client=None):
    _safe_output()
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(prog="fbscheduler", description="Hẹn giờ đăng bài lên Fanpage Facebook.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("validate", "Kiểm tra file bài đăng, không gọi Facebook"), ("schedule", "Hẹn giờ đăng")):
        command = commands.add_parser(name, help=text)
        command.add_argument("posts", help="file CSV danh sách bài đăng")
        command.add_argument("--config", default="pages.json", help="file cấu hình Fanpage (mặc định pages.json)")
    schedule = commands.choices["schedule"]
    schedule.add_argument("--dry-run", action="store_true", help="chỉ in kế hoạch, không gọi Facebook")
    schedule.add_argument("--ledger", default=".fb_ledger.json", help="sổ ghi các bài đã hẹn")
    schedule.add_argument("--env-file", default=".env", help="file chứa token (mặc định .env)")
    args = parser.parse_args(argv)

    try:
        settings = load_settings(args.config)
        posts = load_posts(args.posts, settings)
    except ConfigError as error:
        print("LỖI cấu hình:")
        for problem in error.problems:
            print(f"  - {problem}")
        return EXIT_INVALID

    if args.command == "validate":
        print(f"OK: {len(posts)} bài hợp lệ.")
        return EXIT_OK

    if not args.dry_run:
        load_env_file(args.env_file, environ)
        missing = missing_tokens(settings, posts, environ)
        if missing:
            print(f"Thiếu token trong biến môi trường hoặc file .env: {', '.join(missing)}")
            return EXIT_INVALID

    client = client or GraphClient(version=settings.api_version)
    summary = run(posts, settings, client, Ledger(args.ledger), environ, dry_run=args.dry_run)
    print(
        f"Kết quả: {len(summary.scheduled)} bài {'sẽ đăng' if args.dry_run else 'đã hẹn'}, "
        f"{len(summary.skipped)} bỏ qua, {len(summary.failed)} lỗi."
    )
    return EXIT_FAILED if summary.failed else EXIT_OK
