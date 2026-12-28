# AI Video Studio (GitHub Actions + Cloudflare Workers)

Hệ thống tạo video tự động **5 chế độ** chạy hoàn toàn trên **GitHub Actions** (dựng video miễn phí trên máy chủ Ubuntu) và **Cloudflare Workers** (trang web điều khiển nhanh từ điện thoại / máy tính):

1. **Vẽ tay** (`/`) — Bảng trắng vẽ tay từng nét + bàn tay cầm bút không thương hiệu + phụ đề từng chữ + ảnh bìa tự động.
2. **Kể chuyện / Người que** (`/ke-chuyen`) — Nhân vật người que hoạt hình, khung giải thích, chia đôi màn hình, bản dọc 9:16 & ngang 16:9.
3. **Phim Anime** (`/anime`) — Phim hoạt hình phong cách Anime dựng bằng code, render song song trên GitHub Actions.
4. **Phim Kịch tính** (`/kich-tinh` & `/ke-chuyen/mot-nguoi`) — Phim nhiều vai đối thoại hoặc 1 người kể kịch tính, khung dọc & ngang.
5. **Phim Hay 2D** (`/phim-hay`) — Máy dựng `phim3` được **tích hợp sẵn** trong `phim_hay_engine/` (không còn phụ thuộc kho GitHub bên ngoài).

---

## Điểm mới đã hoàn thiện & vá lỗi

- **Gỡ bỏ toàn bộ thương hiệu cũ**: Đã làm sạch chữ trên thân bút (`hand.png`, `hand_to.png`), thay mới `logo.png`, `app_icon_180.png`, `app_icon_512.png`, bỏ toàn bộ tên kênh / hotline / hashtag mặc định cũ; cho phép tự nhập tên kênh và thông tin liên hệ trên giao diện (có thể để trống).
- **Tích hợp giọng đọc ElevenLabs & CapCut đa ngôn ngữ**: Hỗ trợ **121 giọng** cho **5 ngôn ngữ**:
  - 🇺🇸 **Tiếng Anh (EN)** — Adam & các giọng kể chuyện Mỹ/Anh
  - 🇰🇷 **Tiếng Hàn (KO)** — Chang wook, KKC RADIO, Adam Multilingual, CapCut KO
  - 🇯🇵 **Tiếng Nhật (JA)** — Otani, Ishibashi, Adam Multilingual, CapCut JA
  - 🇻🇳 **Tiếng Việt (VI)** — CapCut Nam/Nữ siêu nhanh + **VieNeu-TTS** miền Bắc
  - 🇨🇳 **Tiếng Trung (ZH)** — ElevenLabs Mandarin
  - Có nút **▶ Nghe thử** trực tiếp ngay trên Cloudflare Worker (không cần API key!).
- **Hỗ trợ font chữ CJK (Hàn / Nhật / Trung)**: Cài `fonts-noto-cjk` trong tất cả workflow và tự động fallback font CJK khi vẽ tiêu đề & phụ đề.
- **Vá lỗi mã nguồn**:
  - Sửa model Claude không tồn tại (`claude-sonnet-5-5` → `claude-sonnet-4-5`, fallback `claude-sonnet-4-20250514`).
  - Sửa đường dẫn `file://` không tương thích Windows (`Path.resolve().as_uri()`).
  - Đóng gói sẵn `phim_hay_engine/phim3` + `phim_hay_engine/phan_mem/am_thanh.py`.
  - Gỡ bỏ `REPO` và `CLOUDFLARE_ACCOUNT_ID` cố định của tác giả cũ để triển khai được trên **mọi tài khoản GitHub & Cloudflare**.

---

## Hướng dẫn triển khai lên GitHub & Cloudflare của bạn

### 1. Đẩy code lên repo GitHub mới của bạn
```bash
git remote set-url origin https://github.com/<tai-khoan-cua-ban>/<ten-repo>.git
git push -u origin main
```
*(Khuyên dùng repo **Public** nếu muốn dùng GitHub Actions miễn phí không giới hạn phút.)*

### 2. Khai báo GitHub Secrets (`Settings → Secrets and variables → Actions`)

| Tên Secret | Bắt buộc | Mô tả |
|---|---|---|
| `CF_API_TOKEN` | ✅ | Cloudflare API Token có quyền **Edit Cloudflare Workers** |
| `GH_PAT` | ✅ | GitHub Personal Access Token (quyền `repo` + `workflow`) để web gửi lệnh dựng |
| `APP_PASSWORD` | ✅ | Mật khẩu đăng nhập trang web điều khiển |
| `CF_ACCOUNT_ID` | Tuỳ chọn | Chỉ cần nếu API Token thuộc nhiều tài khoản Cloudflare |
| `CF_WORKER_NAME` | Tuỳ chọn | Tên Worker riêng (mặc định: `ai-video-studio`) |
| `CLAUDE_KEY` | Tuỳ chọn | Anthropic API Key nếu muốn dùng nút AI tự viết kịch bản trên web |
| `SUPADATA_KEY` | Tuỳ chọn | Supadata API Key nếu muốn tự lấy lời video TikTok/YouTube/Facebook |
| `ELEVENLABS_API_KEY` | Tuỳ chọn | API Key ElevenLabs chính chủ (nếu để trống vẫn dùng giao thức tích hợp miễn phí) |

### 3. Deploy trang web lên Cloudflare Workers
Vào tab **Actions → Dang trang web → Run workflow**.
- Workflow sẽ tự truyền `--var REPO:<tai-khoan>/<ten-repo>` của bạn và tự đẩy các secret lên Cloudflare Worker.
- Sau khi xong, mở link `https://<ten-worker>.<subdomain>.workers.dev`, đăng nhập bằng `APP_PASSWORD` và sử dụng cả 5 chế độ!

---

## Chạy thử nhanh trên máy cá nhân (Python 3.12)
```bash
# Kiểm tra tạo giọng ElevenLabs / CapCut đa ngôn ngữ (không cần API key)
python engine/elevenlabs_tts.py "Welcome back to AI Video Studio" elevenlabs:adam:pNInz6obpgDQGcFmaJgB test_en.wav

# Kiểm thử dựng nhanh khung hình Vẽ tay (không cần tải VieNeu)
FAKE_TTS=1 python engine/lam_video.py job.json out/
```
