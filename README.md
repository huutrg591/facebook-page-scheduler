# Facebook Page Scheduler

Công cụ dòng lệnh bằng Python hẹn giờ đăng bài lên nhiều Fanpage Facebook qua Graph API.
Danh sách bài viết trong một file CSV; công cụ kiểm tra toàn bộ trước khi gọi Facebook, rồi hẹn giờ từng bài.

## Chức năng

- Quản lý nhiều Fanpage trong một lần chạy; mỗi Fanpage có token riêng.
- Bài chữ, bài kèm ảnh hoặc video (loại media nhận theo đuôi file).
- Kiểm tra trước khi đăng: Fanpage chưa khai báo, sai định dạng giờ, giờ ngoài khoảng cho phép, thiếu file media.
  Mọi lỗi được báo cùng lúc, kèm số dòng trong CSV, và **không** gọi Facebook nếu còn lỗi.
- Chạy lại không đăng trùng: các bài đã hẹn thành công được ghi vào sổ `.fb_ledger.json` và bị bỏ qua ở lần sau.
- Tự thử lại khi mất mạng, Facebook báo lỗi máy chủ hoặc vượt tần suất gọi; lỗi token hay quyền thì dừng ngay ở bài đó.
- Một bài lỗi không làm hỏng các bài khác; kết thúc có thống kê và mã thoát cho script tự động.
- Token đọc từ biến môi trường hoặc file `.env`, được che đi trong mọi thông báo lỗi.
- `--dry-run` in kế hoạch mà không cần token và không gọi Facebook.

## Cài đặt

Cần Python 3.10 trở lên.

```powershell
pip install -r requirements.txt
```

## Chuẩn bị

1. Tạo ứng dụng trên Meta for Developers, thêm hai quyền `pages_manage_posts` và `pages_read_engagement`
   cho ứng dụng, rồi lấy **Page access token** có các quyền đó (kèm `pages_show_list`). Trong Graph API Explorer:
   cấp quyền, bấm *Generate Access Token*, rồi ở mục *User or Page* chọn đúng Fanpage; ô *Access Token*
   lúc đó là token của Fanpage.
2. Sao chép `examples/pages.example.json` thành `pages.json`, điền `page_id` của từng Fanpage.
3. Sao chép `.env.example` thành `.env`, điền token. Hai file này đã nằm trong `.gitignore`.
4. Soạn danh sách bài đăng theo mẫu `examples/posts.example.csv`.

### File bài đăng (CSV)

| Cột | Ý nghĩa |
|---|---|
| `page` | Tên Fanpage đã khai báo trong `pages.json` |
| `when` | Giờ đăng theo giờ địa phương, dạng `YYYY-MM-DD HH:MM` (mặc định UTC+7) |
| `message` | Nội dung bài (là chú thích nếu có media) |
| `media` | Đường dẫn ảnh hoặc video, tính từ thư mục chứa file CSV; có thể để trống |

Muốn đăng kèm ảnh hoặc video, ghi đường dẫn file vào cột `media`. File mẫu chỉ có bài chữ và các ngày trong
mẫu sẽ hết hạn, nên hãy đổi sang ngày sắp tới khi thử.

Giờ đăng phải sau hiện tại ít nhất 10 phút và không quá 30 ngày. Hai giới hạn này chỉnh được bằng
`min_lead_minutes`, `max_lead_days` trong `pages.json`, phòng khi Facebook đổi quy định.

## Cách dùng

```powershell
python -m fbscheduler validate posts.csv
python -m fbscheduler schedule posts.csv --dry-run
python -m fbscheduler schedule posts.csv
```

| Mã thoát | Ý nghĩa |
|---|---|
| 0 | Thành công |
| 1 | Có bài bị Facebook từ chối hoặc lỗi mạng |
| 2 | Cấu hình hoặc file bài đăng sai, hoặc thiếu token |

## Cấu trúc

```text
fbscheduler/
├── config.py     đọc và kiểm tra cấu hình, CSV, token
├── graph.py      gọi Graph API, thử lại, che token
├── scheduler.py  điều phối từng bài và sổ ghi kết quả
└── cli.py        dòng lệnh validate và schedule
tests/            kiểm thử tự động
```

## Kiểm thử

```powershell
python -m unittest discover -s tests -t .
```

Các test gọi API được thay bằng phiên giả lập: kiểm tra địa chỉ, nội dung gửi đi, thử lại, che token,
sổ chống đăng trùng và mã thoát.

## Đã chạy thực tế

Ngày 19/12/2026, công cụ được chạy thật bằng token của một Fanpage và hẹn giờ thành công một bài chữ. Kết quả được xác nhận
bằng cách đọc lại danh sách bài hẹn giờ của Fanpage qua Graph API: bài có mã `<page_id>_<post_id>`, giờ hẹn
đúng và trạng thái chưa đăng. Chạy lại lần hai, công cụ bỏ qua bài này nhờ sổ `.fb_ledger.json`.

Chưa thử với bài kèm ảnh hoặc video trên Fanpage thật; phần này mới được kiểm thử bằng phiên giả lập.

## Lưu ý

- Token cấp quyền đăng bài thay cho Fanpage: giữ bí mật, không đưa lên GitHub.
- Token lấy từ Graph API Explorer chỉ sống khoảng 1 giờ; dùng lâu dài cần token dài hạn.
- Chỉ dùng cho Fanpage do bạn quản lý, theo điều khoản của Meta.
