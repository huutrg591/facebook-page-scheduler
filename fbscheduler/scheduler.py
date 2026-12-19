"""Điều phối: bỏ bài đã hẹn, gọi API từng bài, ghi sổ kết quả."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .graph import GraphError


class Ledger:
    """Sổ ghi các bài đã hẹn giờ thành công, để chạy lại không đăng trùng."""

    def __init__(self, path):
        self.path = Path(path)
        try:
            self.entries = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.entries = {}

    def has(self, key):
        return key in self.entries

    def add(self, key, post_id, when):
        self.entries[key] = {"post_id": post_id, "scheduled_for": when.isoformat()}
        # Ghi ra file tạm rồi đổi tên để sổ không bị hỏng nếu máy tắt giữa chừng.
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(self.entries, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, self.path)


@dataclass
class Summary:
    scheduled: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    failed: list = field(default_factory=list)


def run(posts, settings, client, ledger, environ, dry_run=False, out=print):
    summary = Summary()
    for post in sorted(posts, key=lambda p: p.when):
        label = f"Dòng {post.row} ({post.page}, {post.when:%Y-%m-%d %H:%M})"
        if ledger.has(post.key):
            summary.skipped.append(post)
            out(f"BỎ QUA  {label}: đã hẹn giờ trước đó")
            continue
        if dry_run:
            summary.scheduled.append(post)
            kind = f", kèm {post.media_kind}" if post.media else ""
            out(f"SẼ ĐĂNG {label}{kind}: {post.message[:50]}")
            continue

        page = settings.pages[post.page]
        try:
            post_id = client.schedule_post(
                page.page_id,
                environ[page.token_env],
                post.message,
                post.when,
                media=post.media,
                kind=post.media_kind,
            )
        except GraphError as error:
            summary.failed.append((post, str(error)))
            out(f"LỖI     {label}: {error}")
            continue
        ledger.add(post.key, post_id, post.when)
        summary.scheduled.append(post)
        out(f"ĐÃ HẸN  {label}: {post_id}")
    return summary
