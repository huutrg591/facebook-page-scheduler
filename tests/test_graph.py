import unittest

import requests

from fbscheduler.graph import GraphClient, GraphError
from tests.helpers import NOW, FakeResponse, FakeSession, TempDirTestCase

TOKEN = "SECRET-TOKEN-123"


def client(session, sleeps=None):
    return GraphClient(version="v27.0", session=session, sleep=(sleeps.append if sleeps is not None else lambda s: None))


class PayloadTests(TempDirTestCase):
    def test_text_post_goes_to_feed_as_unpublished_with_unix_time(self):
        session = FakeSession(FakeResponse(200, {"id": "111_999"}))

        post_id = client(session).schedule_post("111", TOKEN, "Xin chào", NOW)

        call = session.calls[0]
        self.assertEqual(post_id, "111_999")
        self.assertEqual(call["url"], "https://graph.facebook.com/v27.0/111/feed")
        self.assertEqual(call["data"]["published"], "false")
        self.assertEqual(call["data"]["scheduled_publish_time"], str(int(NOW.timestamp())))
        self.assertEqual(call["data"]["message"], "Xin chào")
        self.assertNotIn(TOKEN, call["url"])
        self.assertIsNone(call["files"])

    def test_image_post_uploads_file_and_returns_post_id(self):
        image = self.dir / "a.jpg"
        image.write_bytes(b"jpg")
        session = FakeSession(FakeResponse(200, {"id": "photo1", "post_id": "111_5"}))

        post_id = client(session).schedule_post("111", TOKEN, "Ảnh", NOW, media=image, kind="image")

        self.assertEqual(post_id, "111_5")
        self.assertTrue(session.calls[0]["url"].endswith("/111/photos"))
        self.assertEqual(session.calls[0]["files"]["source"][0], "a.jpg")

    def test_video_post_uses_description_field(self):
        video = self.dir / "v.mp4"
        video.write_bytes(b"mp4")
        session = FakeSession(FakeResponse(200, {"id": "vid1"}))

        client(session).schedule_post("111", TOKEN, "Clip", NOW, media=video, kind="video")

        self.assertTrue(session.calls[0]["url"].endswith("/111/videos"))
        self.assertEqual(session.calls[0]["data"]["description"], "Clip")
        self.assertNotIn("message", session.calls[0]["data"])


class RetryTests(unittest.TestCase):
    def test_server_error_is_retried_with_growing_delay_then_succeeds(self):
        session = FakeSession(FakeResponse(503), FakeResponse(500), FakeResponse(200, {"id": "ok"}))
        sleeps = []

        post_id = client(session, sleeps).schedule_post("1", TOKEN, "x", NOW)

        self.assertEqual(post_id, "ok")
        self.assertEqual(sleeps, [1, 2])
        self.assertEqual(len(session.calls), 3)

    def test_rate_limit_code_is_retried(self):
        limited = FakeResponse(400, {"error": {"code": 4, "message": "Too many calls"}})
        session = FakeSession(limited, FakeResponse(200, {"id": "ok"}))

        self.assertEqual(client(session).schedule_post("1", TOKEN, "x", NOW), "ok")

    def test_network_error_is_retried(self):
        session = FakeSession(requests.ConnectionError("mất mạng"), FakeResponse(200, {"id": "ok"}))

        self.assertEqual(client(session).schedule_post("1", TOKEN, "x", NOW), "ok")

    def test_invalid_token_is_not_retried(self):
        bad = FakeResponse(400, {"error": {"code": 190, "message": f"Invalid {TOKEN}"}})
        session = FakeSession(bad)

        with self.assertRaises(GraphError) as caught:
            client(session).schedule_post("1", TOKEN, "x", NOW)

        self.assertEqual(len(session.calls), 1)
        self.assertEqual(caught.exception.code, 190)
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_gives_up_after_max_retries(self):
        session = FakeSession(FakeResponse(500))

        with self.assertRaises(GraphError):
            client(session).schedule_post("1", TOKEN, "x", NOW)

        self.assertEqual(len(session.calls), 4)

    def test_network_error_message_does_not_leak_token(self):
        session = FakeSession(requests.ConnectionError(f"proxy {TOKEN}"))

        with self.assertRaises(GraphError) as caught:
            client(session).schedule_post("1", TOKEN, "x", NOW)

        self.assertNotIn(TOKEN, str(caught.exception))

    def test_non_json_error_body_is_still_an_error(self):
        broken = FakeResponse(400, None)

        with self.assertRaises(GraphError):
            client(FakeSession(broken)).schedule_post("1", TOKEN, "x", NOW)


if __name__ == "__main__":
    unittest.main()
