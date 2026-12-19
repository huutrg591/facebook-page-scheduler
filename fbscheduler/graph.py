"""Gọi Facebook Graph API để hẹn giờ đăng bài lên Fanpage."""

import time

import requests

GRAPH_URL = "https://graph.facebook.com"
# Mã lỗi Graph API thường tạm thời (quá tần suất gọi, dịch vụ bận): thử lại được.
RETRYABLE_CODES = {1, 2, 4, 17, 32, 341, 613}


class GraphError(RuntimeError):
    def __init__(self, message, code=None, status=None):
        super().__init__(message)
        self.code = code
        self.status = status


class GraphClient:
    def __init__(self, version="v21.0", session=None, sleep=time.sleep, max_retries=3):
        self.version = version
        self.session = session or requests.Session()
        self.sleep = sleep
        self.max_retries = max_retries

    def schedule_post(self, page_id, token, message, publish_at, media=None, kind=None):
        """Hẹn giờ một bài (chữ, ảnh hoặc video); trả về mã bài Facebook."""
        fields = {
            "published": "false",
            "scheduled_publish_time": str(int(publish_at.timestamp())),
            "access_token": token,
        }
        if media is None:
            endpoint, fields["message"] = "feed", message
        elif kind == "video":
            endpoint, fields["description"] = "videos", message
        else:
            endpoint, fields["message"] = "photos", message

        url = f"{GRAPH_URL}/{self.version}/{page_id}/{endpoint}"
        data = self._post(url, fields, media, token)
        return str(data.get("post_id") or data["id"])

    def _post(self, url, fields, media, token):
        last_error = None
        for attempt in range(self.max_retries + 1):
            if attempt:
                self.sleep(2 ** (attempt - 1))
            try:
                if media is None:
                    response = self.session.post(url, data=fields, timeout=(10, 120))
                else:
                    with open(media, "rb") as handle:
                        response = self.session.post(
                            url, data=fields, files={"source": (media.name, handle)}, timeout=(10, 600)
                        )
            except (requests.ConnectionError, requests.Timeout) as error:
                last_error = GraphError(_hide(f"Lỗi kết nối: {error}", token))
                continue

            payload = _json(response)
            if response.status_code < 400 and "error" not in payload:
                return payload
            error = payload.get("error", {})
            last_error = GraphError(
                _hide(error.get("message") or f"HTTP {response.status_code}", token),
                code=error.get("code"),
                status=response.status_code,
            )
            if response.status_code < 500 and error.get("code") not in RETRYABLE_CODES:
                raise last_error
        raise last_error


def _json(response):
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _hide(text, token):
    """Không để token lọt vào thông báo lỗi hay log."""
    return text.replace(token, "***") if token else text
