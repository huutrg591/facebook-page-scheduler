import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 12, 20, 8, 0, tzinfo=VN)


class FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}

    def json(self):
        if self._payload is None:
            raise ValueError("không phải JSON")
        return self._payload


class FakeSession:
    """Thay requests.Session: ghi lại mọi lần gọi và trả lần lượt các phản hồi đã chuẩn bị."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, data=None, files=None, timeout=None):
        self.calls.append({"url": url, "data": data, "files": files, "timeout": timeout})
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def write_settings(self, **extra):
        data = {"pages": {"shop": {"page_id": "111", "token_env": "TOKEN_SHOP"},
                          "blog": {"page_id": "222", "token_env": "TOKEN_BLOG"}}}
        data.update(extra)
        path = self.dir / "pages.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def write_posts(self, *rows, header="page,when,message,media"):
        path = self.dir / "posts.csv"
        path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
        return path
