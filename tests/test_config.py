import unittest

from fbscheduler.config import ConfigError, load_env_file, load_posts, load_settings, missing_tokens
from tests.helpers import NOW, TempDirTestCase


class SettingsTests(TempDirTestCase):
    def test_defaults_and_pages(self):
        settings = load_settings(self.write_settings())

        self.assertEqual(settings.api_version, "v21.0")
        self.assertEqual(settings.pages["shop"].page_id, "111")
        self.assertEqual(settings.timezone.utcoffset(None).total_seconds(), 7 * 3600)

    def test_reports_bad_values(self):
        path = self.write_settings(utc_offset_hours=99, max_lead_days=-1)
        path.write_text(path.read_text(encoding="utf-8").replace('"pages"', '"x"'), encoding="utf-8")

        with self.assertRaises(ConfigError) as caught:
            load_settings(path)

        text = " ".join(caught.exception.problems)
        for expected in ("pages", "utc_offset_hours", "max_lead_days"):
            self.assertIn(expected, text)

    def test_page_needs_id_and_token_name(self):
        path = self.dir / "pages.json"
        path.write_text('{"pages": {"shop": {"page_id": "1"}}}', encoding="utf-8")

        with self.assertRaises(ConfigError):
            load_settings(path)


class PostsTests(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.settings = load_settings(self.write_settings())

    def load(self, *rows, **kwargs):
        return load_posts(self.write_posts(*rows, **kwargs), self.settings, now=NOW)

    def test_valid_rows_are_read_with_local_timezone(self):
        posts = self.load('shop,2026-12-25 09:30,"Xin chào, cả nhà",', "blog,2026-12-26 20:00,Tin mới,")

        self.assertEqual([p.page for p in posts], ["shop", "blog"])
        self.assertEqual(posts[0].message, "Xin chào, cả nhà")
        self.assertEqual(posts[0].when.utcoffset().total_seconds(), 7 * 3600)
        self.assertIsNone(posts[0].media)

    def test_every_bad_row_is_reported_with_its_line_number(self):
        with self.assertRaises(ConfigError) as caught:
            self.load(
                "nope,2026-12-25 09:30,Hi,",
                "shop,25/12/2026,Hi,",
                "shop,2026-12-20 08:05,Quá gần,",
                "shop,2027-03-01 09:00,Quá xa,",
                "shop,2026-12-25 09:30,,",
                "shop,2026-12-25 09:30,Có ảnh,missing.png",
            )

        text = "\n".join(caught.exception.problems)
        for line in ("Dòng 2", "Dòng 3", "Dòng 4", "Dòng 5", "Dòng 6", "Dòng 7"):
            self.assertIn(line, text)

    def test_window_edges_are_inclusive(self):
        posts = self.load("shop,2026-12-20 08:10,vừa đủ,", "shop,2027-01-19 08:00,xa nhất,")

        self.assertEqual(len(posts), 2)

    def test_media_is_resolved_next_to_the_csv_and_typed_by_extension(self):
        (self.dir / "a.jpg").write_bytes(b"x")
        (self.dir / "v.mp4").write_bytes(b"x")

        posts = self.load("shop,2026-12-25 09:30,Ảnh,a.jpg", "shop,2026-12-26 09:30,,v.mp4")

        self.assertEqual((posts[0].media, posts[0].media_kind), (self.dir / "a.jpg", "image"))
        self.assertEqual(posts[1].media_kind, "video")

    def test_unsupported_media_and_missing_columns(self):
        (self.dir / "doc.pdf").write_bytes(b"x")
        with self.assertRaises(ConfigError):
            self.load("shop,2026-12-25 09:30,Hi,doc.pdf")
        with self.assertRaises(ConfigError) as caught:
            self.load("shop,2026-12-25", header="page,when")
        self.assertIn("message", str(caught.exception))

    def test_key_changes_with_content_but_not_with_row_number(self):
        a, b = self.load("shop,2026-12-25 09:30,Một,", "shop,2026-12-25 09:30,Hai,")
        again = self.load("shop,2026-12-25 09:30,Một,")[0]

        self.assertNotEqual(a.key, b.key)
        self.assertEqual(a.key, again.key)


class TokenTests(TempDirTestCase):
    def test_only_tokens_of_used_pages_are_required(self):
        settings = load_settings(self.write_settings())
        posts = load_posts(self.write_posts("shop,2026-12-25 09:30,Hi,"), settings, now=NOW)

        self.assertEqual(missing_tokens(settings, posts, {}), ["TOKEN_SHOP"])
        self.assertEqual(missing_tokens(settings, posts, {"TOKEN_SHOP": "x"}), [])

    def test_env_file_does_not_override_existing_variables(self):
        env_file = self.dir / ".env"
        env_file.write_text("# ghi chú\nTOKEN_SHOP='abc'\nTOKEN_BLOG=xyz\n", encoding="utf-8")
        environ = {"TOKEN_BLOG": "đã có"}

        load_env_file(env_file, environ)

        self.assertEqual(environ, {"TOKEN_BLOG": "đã có", "TOKEN_SHOP": "abc"})


if __name__ == "__main__":
    unittest.main()
