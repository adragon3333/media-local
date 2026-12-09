# 📥 Media Local — Tải video & album ảnh

**Dán link, chọn định dạng, tải về máy.** Giao diện tiếng Việt chạy trên máy tính, có quét kênh TikTok và chọn tải hàng loạt.

🎁 Chia sẻ miễn phí cho cộng đồng **Cùng Vọc AI | Chia Sẻ Tool & Công Nghệ**.

## ✨ Tool làm được gì?

- Tải video từ YouTube, TikTok, Facebook, Douyin và các nền tảng có trong giao diện.
- Quét bài công khai của kênh TikTok, xem ảnh bìa, tìm kiếm và chọn video để tải hàng loạt.
- Chọn chất lượng video theo các luồng có sẵn của từng bài.
- Tải âm thanh MP3 / M4A; tải ảnh hoặc album ZIP khi bài có hỗ trợ.
- Theo dõi tiến độ, xem lịch sử và lưu lại file đã xử lý.

> Khả năng tải phụ thuộc từng link và phản hồi của nền tảng. Thời gian quét kênh tùy số bài, kết nối mạng và giới hạn truy cập; không phải kênh nào cũng quét xong dưới 2 phút.

## 🚀 Cách dễ nhất: nhờ Codex cài giúp

**Dành cho người chưa quen cài thư viện hoặc dùng terminal.** Bản hiện tại hướng dẫn cho Windows 10/11, máy Intel/AMD 64-bit.

1. Vào repo này, chọn **Code → Download ZIP**, rồi giải nén ra một thư mục cố định, ví dụ `C:\Tools\media-local`. Nếu repo đang Private, bạn cần được cấp quyền và đăng nhập GitHub để tải.
2. Mở **Codex**, chọn thư mục vừa giải nén làm thư mục dự án.
3. Sao chép và gửi nguyên đoạn dưới đây cho Codex:

```text
Hãy cài đặt và chạy dự án Media Local trong thư mục hiện tại trên máy Windows của tôi.

Đọc README.md và mã nguồn trước khi làm. Kiểm tra các thành phần đã có,
chỉ cài những gì còn thiếu từ nguồn chính thức:
- Python 3.12, tạo môi trường .venv ngay trong thư mục dự án.
- Cài các thư viện trong requirements.txt vào .venv.
- Google Chrome để các bộ xử lý dùng Playwright có thể chạy.
- FFmpeg và ffprobe, bảo đảm tiến trình server gọi được cả hai.
- Deno cho Windows 64-bit: tải bản chính thức, giải nén để có runtime/deno.exe.

Khởi động server.py bằng Python trong .venv, mở http://127.0.0.1:8766.
Kiểm tra giao diện và API /api/platforms trả HTTP 200. Nếu cổng bị chiếm,
hãy xác định ứng dụng đang dùng, không tự tắt ứng dụng khác.
Kiểm tra file "Mo ung dung.vbs" để lần sau tôi chỉ cần nhấp đúp để mở.
Không xóa dữ liệu hoặc thay đổi tính năng của tool để cài đặt.
Cuối cùng báo đường dẫn mở tool và thành phần nào còn chưa cài được.
```

4. Làm theo các bước cấp quyền cài đặt mà Codex hiển thị nếu có.
5. Khi cài xong, lần sau chỉ cần nhấp đúp **`Mo ung dung.vbs`** trong thư mục dự án.

**Địa chỉ mặc định: [http://127.0.0.1:8766](http://127.0.0.1:8766).** Đây là địa chỉ trên máy của bạn, không phải website để gửi cho người khác dùng chung.

## 🔧 Tự cài trên Windows

Nếu muốn tự cài, làm một lần theo các bước dưới đây. Các lần dùng sau mở bằng file `.vbs`, không cần gõ lệnh.

### 1. Chuẩn bị

- Cài [Python 3.12](https://www.python.org/downloads/windows/) và bật tùy chọn **Add Python to PATH** khi cài.
- Cài [Google Chrome](https://www.google.com/chrome/).
- Cài FFmpeg cùng ffprobe. Có thể dùng PowerShell:

```powershell
winget install --exact --id Gyan.FFmpeg
```

Sau khi cài, mở lại PowerShell và kiểm tra:

```powershell
py -3.12 --version
ffmpeg -version
ffprobe -version
```

Nếu lệnh nào chưa nhận, hoàn tất cài đặt/PATH của thành phần đó trước khi tiếp tục.

### 2. Cài thư viện

Tải ZIP và giải nén dự án. Trong thư mục chứa `server.py`, mở PowerShell và chạy:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Không cần kích hoạt môi trường và không cần thay đổi chính sách thực thi PowerShell.

### 3. Bổ sung Deno cho YouTube

Từ [trang phát hành chính thức của Deno](https://github.com/denoland/deno/releases/latest), tải file **`deno-x86_64-pc-windows-msvc.zip`**. Giải nén `deno.exe`, tạo thư mục `runtime` trong dự án và đặt file vào đó:

```text
media-local/
├── .venv/
├── assets/
├── runtime/
│   └── deno.exe
├── requirements.txt
├── server.py
└── Mo ung dung.vbs
```

[Hướng dẫn Deno chính thức](https://docs.deno.com/runtime/getting_started/installation/) có thông tin về các gói cho từng hệ điều hành. Hướng dẫn ở đây dành cho Windows x64.

### 4. Mở tool

Nhấp đúp **`Mo ung dung.vbs`**, đợi server khởi động và trình duyệt mở giao diện.

Nếu cần xem lỗi khởi động, chạy trực tiếp:

```powershell
.\.venv\Scripts\python.exe server.py
```

Sau đó vào **http://127.0.0.1:8766**. Giữ cửa sổ này mở trong lúc sử dụng nếu khởi động bằng lệnh.

## 🎬 Cách sử dụng

### Tải một video hoặc bài đăng

1. Sao chép link video / bài đăng từ nền tảng cần tải.
2. Dán vào ô trên cùng; tool tự nhận diện và lấy các lựa chọn tải.
3. Chọn tab **Video**, **Âm thanh** hoặc **Ảnh** tùy nội dung.
4. Bấm tải ở chất lượng / định dạng mong muốn và chờ xử lý.
5. File sẽ được tải qua trình duyệt. Nếu chưa thấy, bấm **Lưu file** trong phần **Gần đây**.

### Quét và tải kênh TikTok

1. Dán link kênh dạng `https://www.tiktok.com/@tenkenh`.
2. Bấm **Quét kênh**, chờ danh sách bài công khai xuất hiện.
3. Tìm kiếm, lọc và chọn video cần tải, hoặc chọn tất cả.
4. Bắt đầu tải hàng loạt và theo dõi tiến độ ngay trong giao diện.

Danh sách có thể hiển thị dần khi đang quét. Kênh lớn có thể mất nhiều thời gian; nên thử một vài video trước khi chọn tải toàn bộ.

## 📁 File nằm ở đâu?

- File lưu qua trình duyệt thường nằm trong **Downloads**, hoặc thư mục bạn đã chọn trong cài đặt trình duyệt.
- Bản file đã xử lý nằm trong thư mục **`downloads`** của ứng dụng.
- Lịch sử nằm trong `jobs.json`, dữ liệu quét kênh nằm trong `channels.json`.
- Giữ nguyên thư mục dự án để lần sau mở lại. Đừng xóa `.venv` hoặc `runtime` nếu vẫn dùng tool.

## ❓ Lỗi thường gặp

| Hiện tượng | Cách xử lý |
| --- | --- |
| Nhấp `.vbs` nhưng giao diện không mở được | Chạy `server.py` bằng lệnh ở trên để xem lỗi, hoặc nhờ Codex kiểm tra môi trường. |
| `No module named ...` | Chạy lại lệnh cài `requirements.txt` bằng đúng Python trong `.venv`. |
| Báo thiếu Chrome | Cài Google Chrome; không cần tự nạp cookies để bắt đầu sử dụng. |
| Báo thiếu FFmpeg / ghép file thất bại | Kiểm tra `ffmpeg -version`, `ffprobe -version`, rồi khởi động lại ứng dụng. |
| YouTube thiếu lựa chọn chất lượng | Kiểm tra có `runtime/deno.exe`; thử phân tích lại link. Chất lượng còn phụ thuộc video. |
| Link tải bị lỗi hoặc hết hạn | Dán lại link gốc để lấy thông tin mới; thử một link công khai khác để đối chiếu. |
| Quét kênh TikTok chậm | Chờ thêm hoặc thử lại sau; tốc độ phụ thuộc số bài và phản hồi TikTok. |
| Cổng `8766` đang được dùng | Nếu là Media Local đang chạy thì mở lại địa chỉ đó; nếu là ứng dụng khác, nhờ Codex đổi cổng và cập nhật file mở tương ứng. |

Khi nhờ hỗ trợ, gửi **tên nền tảng, link gặp lỗi và ảnh thông báo lỗi** để dễ kiểm tra.

## 🔄 Cập nhật

Nếu cài bằng Git: vào thư mục dự án, chạy `git pull`, cài lại `requirements.txt` nếu có thay đổi, rồi khởi động lại server.

Nếu cài bằng ZIP: giải nén bản mới vào thư mục riêng rồi nhờ Codex chuyển dữ liệu cần giữ và cài lại môi trường. Không chép đè hoặc xóa thư mục dữ liệu khi chưa sao lưu.

## 📄 Giấy phép

Dự án sử dụng [giấy phép MIT](license.md). Giữ nguyên thông báo bản quyền và giấy phép khi chia sẻ lại mã nguồn. Chỉ tải và sử dụng nội dung mà bạn có quyền sử dụng.
