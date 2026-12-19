"""Đọc cấu hình Fanpage (JSON) và danh sách bài đăng (CSV), kiểm tra trước khi gọi API."""

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".wmv"}
TIME_FORMAT = "%Y-%m-%d %H:%M"


class ConfigError(ValueError):
    """Cấu hình sai; `problems` liệt kê từng lỗi."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Page:
    key: str
    page_id: str
    token_env: str


@dataclass(frozen=True)
class Settings:
    pages: dict
    api_version: str = "v21.0"
    utc_offset_hours: float = 7
    # Facebook chỉ nhận bài hẹn giờ trong một khoảng; chỉnh ở đây nếu quy định thay đổi.
    min_lead_minutes: int = 10
    max_lead_days: int = 30

    @property
    def timezone(self):
        return timezone(timedelta(hours=self.utc_offset_hours))


@dataclass(frozen=True)
class Post:
    row: int
    page: str
    when: datetime
    message: str
    media: Path | None = None

    @property
    def media_kind(self):
        if self.media is None:
            return None
        return "video" if self.media.suffix.lower() in VIDEO_EXTENSIONS else "image"

    @property
    def key(self):
        """Mã định danh nội dung bài; dùng để không hẹn giờ trùng một bài hai lần."""
        raw = "|".join([self.page, self.when.isoformat(), self.message, self.media.name if self.media else ""])
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def load_settings(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError([f"Không tìm thấy file cấu hình: {path}"]) from None
    except json.JSONDecodeError as error:
        raise ConfigError([f"File cấu hình không phải JSON hợp lệ: {error}"]) from None

    problems = []
    pages = {}
    raw_pages = data.get("pages") if isinstance(data, dict) else None
    if not isinstance(raw_pages, dict) or not raw_pages:
        problems.append("pages phải là danh sách ít nhất một Fanpage.")
    else:
        for key, item in raw_pages.items():
            if not isinstance(item, dict) or not item.get("page_id") or not item.get("token_env"):
                problems.append(f"Fanpage '{key}': cần page_id và token_env.")
                continue
            pages[key] = Page(key=key, page_id=str(item["page_id"]), token_env=str(item["token_env"]))

    defaults = Settings(pages={})
    values = {}
    for name in ("api_version", "utc_offset_hours", "min_lead_minutes", "max_lead_days"):
        values[name] = data.get(name, getattr(defaults, name)) if isinstance(data, dict) else getattr(defaults, name)
    if not isinstance(values["utc_offset_hours"], (int, float)) or not -12 <= values["utc_offset_hours"] <= 14:
        problems.append("utc_offset_hours phải từ -12 đến 14.")
    for name in ("min_lead_minutes", "max_lead_days"):
        if not isinstance(values[name], int) or values[name] < 0:
            problems.append(f"{name} phải là số nguyên không âm.")
    if problems:
        raise ConfigError(problems)
    return Settings(pages=pages, **values)


def load_posts(csv_path, settings, now=None):
    """Trả về danh sách bài hợp lệ, hoặc ném ConfigError chứa lỗi của mọi dòng."""
    csv_path = Path(csv_path)
    now = now or datetime.now(settings.timezone)
    try:
        text = csv_path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ConfigError([f"Không tìm thấy file bài đăng: {csv_path}"]) from None

    reader = csv.DictReader(text.splitlines())
    missing = {"page", "when", "message"} - set(reader.fieldnames or [])
    if missing:
        raise ConfigError([f"File CSV thiếu cột: {', '.join(sorted(missing))}."])

    posts, problems = [], []
    earliest = now + timedelta(minutes=settings.min_lead_minutes)
    latest = now + timedelta(days=settings.max_lead_days)
    for row_number, row in enumerate(reader, start=2):
        errors = []
        page = (row.get("page") or "").strip()
        message = (row.get("message") or "").strip()
        media_name = (row.get("media") or "").strip()

        if page not in settings.pages:
            errors.append(f"Fanpage '{page}' chưa khai báo trong cấu hình.")
        when = _parse_time(row.get("when"), settings.timezone)
        if when is None:
            errors.append(f"Giờ đăng phải có dạng YYYY-MM-DD HH:MM (nhận được '{row.get('when')}').")
        elif not earliest <= when <= latest:
            errors.append(
                f"Giờ đăng phải sau hiện tại ít nhất {settings.min_lead_minutes} phút "
                f"và không quá {settings.max_lead_days} ngày."
            )
        media = None
        if media_name:
            media = Path(media_name) if Path(media_name).is_absolute() else csv_path.parent / media_name
            if not media.is_file():
                errors.append(f"Không thấy file media: {media_name}.")
            elif media.suffix.lower() not in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
                errors.append(f"Định dạng media không hỗ trợ: {media.suffix}.")
        if not message and not media_name:
            errors.append("Bài cần có nội dung hoặc media.")

        if errors:
            problems.extend(f"Dòng {row_number}: {error}" for error in errors)
        else:
            posts.append(Post(row=row_number, page=page, when=when, message=message, media=media))
    if problems:
        raise ConfigError(problems)
    return posts


def _parse_time(value, tz):
    try:
        return datetime.strptime((value or "").strip(), TIME_FORMAT).replace(tzinfo=tz)
    except ValueError:
        return None


def missing_tokens(settings, posts, environ):
    """Tên biến môi trường chứa token còn thiếu của các Fanpage thật sự được dùng."""
    used = {settings.pages[post.page].token_env for post in posts}
    return sorted(name for name in used if not environ.get(name))


def load_env_file(path, environ):
    """Đọc file .env dạng KEY=VALUE; không ghi đè biến đã có sẵn."""
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        environ.setdefault(name.strip(), value.strip().strip("'\""))
