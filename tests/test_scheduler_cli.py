import contextlib
import io
import json
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

from fbscheduler.cli import main
from fbscheduler.config import load_posts, load_settings
from fbscheduler.graph import GraphError
from fbscheduler.scheduler import Ledger, run
from tests.helpers import NOW, TempDirTestCase


def soon():
    """Một giờ hợp lệ: hai ngày nữa, tính theo đồng hồ máy."""
    return (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")


class FakeClient:
    def __init__(self, fail_on=()):
        self.fail_on = set(fail_on)
        self.calls = []

    def schedule_post(self, page_id, token, message, publish_at, media=None, kind=None):
        self.calls.append((page_id, token, message))
        if message in self.fail_on:
            raise GraphError("Facebook từ chối")
        return f"{page_id}_{len(self.calls)}"


class RunTests(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.settings = load_settings(self.write_settings())
        self.posts = load_posts(
            self.write_posts("shop,2026-12-26 09:00,Hai,", "blog,2026-12-25 09:00,Một,"), self.settings, now=NOW
        )
        self.ledger = Ledger(self.dir / "ledger.json")
        self.environ = {"TOKEN_SHOP": "ts", "TOKEN_BLOG": "tb"}
        self.lines = []

    def go(self, client, **kwargs):
        return run(self.posts, self.settings, client, self.ledger, self.environ, out=self.lines.append, **kwargs)

    def test_posts_go_out_in_time_order_with_the_right_page_token(self):
        client = FakeClient()

        summary = self.go(client)

        self.assertEqual(client.calls, [("222", "tb", "Một"), ("111", "ts", "Hai")])
        self.assertEqual(len(summary.scheduled), 2)

    def test_second_run_skips_posts_already_in_the_ledger(self):
        self.go(FakeClient())
        second = FakeClient()

        summary = run(
            self.posts, self.settings, second, Ledger(self.dir / "ledger.json"), self.environ, out=self.lines.append
        )

        self.assertEqual(second.calls, [])
        self.assertEqual(len(summary.skipped), 2)

    def test_one_failure_does_not_stop_the_rest_and_is_not_recorded(self):
        client = FakeClient(fail_on={"Một"})

        summary = self.go(client)

        self.assertEqual(len(client.calls), 2)
        self.assertEqual([p.message for p, _ in summary.failed], ["Một"])
        self.assertEqual(len(Ledger(self.dir / "ledger.json").entries), 1)

    def test_dry_run_makes_no_calls_and_writes_no_ledger(self):
        client = FakeClient()

        summary = self.go(client, dry_run=True)

        self.assertEqual(client.calls, [])
        self.assertEqual(len(summary.scheduled), 2)
        self.assertFalse((self.dir / "ledger.json").exists())

    def test_ledger_is_valid_json_with_post_id(self):
        self.go(FakeClient())

        data = json.loads((self.dir / "ledger.json").read_text(encoding="utf-8"))

        self.assertEqual({v["post_id"] for v in data.values()}, {"222_1", "111_2"})


class CliTests(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.config = str(self.write_settings())
        self.ledger = str(self.dir / "ledger.json")
        self.env_file = str(self.dir / "no.env")

    def call(self, *args, environ=None, client=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(args), environ={} if environ is None else environ, client=client)
        return code, out.getvalue()

    def posts(self, *rows):
        return str(self.write_posts(*rows))

    def test_invalid_posts_exit_2_and_list_problems(self):
        code, text = self.call("validate", self.posts("zzz,2020-01-01 00:00,Hi,"), "--config", self.config)

        self.assertEqual(code, 2)
        self.assertIn("Dòng 2", text)

    def test_schedule_without_token_stops_before_any_call(self):
        client = FakeClient()
        when = soon()
        code, text = self.call(
            "schedule", self.posts(f"shop,{when},Hi,"), "--config", self.config,
            "--ledger", self.ledger, "--env-file", self.env_file, client=client,
        )

        self.assertEqual(code, 2)
        self.assertIn("TOKEN_SHOP", text)
        self.assertEqual(client.calls, [])

    def test_schedule_success_and_failure_exit_codes(self):
        when = soon()
        csv_path = self.posts(f"shop,{when},Tốt,", f"shop,{when},Hỏng,")
        env = {"TOKEN_SHOP": "tok"}
        common = ("schedule", csv_path, "--config", self.config, "--env-file", self.env_file)

        code, text = self.call(*common, "--ledger", self.ledger, environ=env, client=FakeClient(fail_on={"Hỏng"}))

        self.assertEqual(code, 1)
        self.assertIn("1 bài đã hẹn", text)
        self.assertIn("1 lỗi", text)
        self.assertNotIn("tok", text.replace("Facebook từ chối", ""))

    def test_dry_run_needs_no_token(self):
        when = soon()

        code, text = self.call(
            "schedule", self.posts(f"shop,{when},Hi,"), "--config", self.config,
            "--dry-run", "--ledger", self.ledger, client=FakeClient(),
        )

        self.assertEqual(code, 0)
        self.assertIn("SẼ ĐĂNG", text)

    def test_vietnamese_output_survives_a_non_utf8_stream(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252")
        with mock.patch.object(sys, "stdout", stream):
            main(["validate", self.posts("zzz,2020-01-01 00:00,Hi,"), "--config", self.config], environ={})
        stream.flush()

        self.assertIn("Dòng 2", raw.getvalue().decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
