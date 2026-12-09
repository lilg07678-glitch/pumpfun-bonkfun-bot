# QBK Trading Terminal - Full Source & Local Setup

Bản xuất ngày 09/12/2026. Mã nguồn ứng dụng giữ nguyên commit
8abf1886c23bcec88eb5563544f744d988364fe2 (qbk/offline-test).
Các file trong local_setup/ được thêm để cài đặt, không sửa engine gốc.
SOURCE_MANIFEST.json liệt kê SHA-256 từng file và commit nguồn.

## 1. Cách nhanh nhất trên Windows 10/11

1. Giải nén ZIP vào thư mục ngắn, ví dụ C:\QBK.
2. Cài Python 3.12 x64 từ https://www.python.org/downloads/
   hoặc chạy PowerShell:

       winget install --exact --id Python.Python.3.12

   Mở lại Terminal sau khi cài. Kiểm tra: py -3.12 --version
3. Mở thư mục QBK_Trading_Terminal, chạy START_PAPER.cmd.
4. Mở trình duyệt http://127.0.0.1:8000/
5. Bấm thử ngay với 2.000 USD. Đây là replay lịch sử, không cần Docker,
   RPC, ví thật, Node.js hoặc API key. Ctrl+C để dừng server.

Nếu muốn cài đầy đủ thư viện bot gốc trên Windows, mở PowerShell ở thư mục
QBK_Trading_Terminal và chạy script local_setup/setup_windows.ps1.
Nếu Windows chặn script, xem nội dung script và dùng các lệnh sau trực tiếp:

    py -3.12 -m venv .qbk-tools-win
    .\.qbk-tools-win\Scripts\python.exe -m pip install uv
    .\.qbk-tools-win\Scripts\uv.exe sync --locked --no-dev --python 3.12

Không vô hiệu hóa cơ chế bảo mật của hệ điều hành. Môi trường Windows và
Linux không thể chia sẻ cùng thư mục .venv; dùng hai bản giải nén riêng.
UI paper hoạt động với thư viện chuẩn Python; cài uv chỉ cần khi muốn
chạy engine gốc và regression suite.

## 2. Research Lab: ba agent độc lập trên Windows

Khuyến nghị WSL2 + Ubuntu 24.04 + Docker Desktop, Linux containers.
Yêu cầu CPU x64/ARM64 tương thích, bật virtualization; tối thiểu đề xuất
8 GB RAM, còn trống 15 GB đĩa (không phải benchmark phần cứng).

PowerShell (quyền Administrator khi Windows yêu cầu):

    wsl --install -d Ubuntu-24.04

Nếu tên distro không có, kiểm tra wsl --list --online và chọn Ubuntu 24.04.
Khởi động lại máy nếu Windows yêu cầu.

Tải Docker Desktop: https://www.docker.com/products/docker-desktop/
Hướng dẫn WSL: https://docs.docker.com/desktop/features/wsl/
Bật Settings > Resources > WSL Integration cho Ubuntu 24.04.
Docker Desktop có điều khoản giấy phép riêng; kiểm tra trước khi dùng thương mại.
Hướng dẫn WSL: https://learn.microsoft.com/windows/wsl/install

Mở Ubuntu (WSL). Nếu đã giải nén vào C:\QBK\QBK_Trading_Terminal:

    cp -r /mnt/c/QBK/QBK_Trading_Terminal ~/qbk-terminal
    cd ~/qbk-terminal
    bash local_setup/setup_wsl.sh
    bash local_setup/start_lab.sh

Đổi đường dẫn cp nếu anh giải nén ở nơi khác. Chạy trong thư mục Linux
để tránh lỗi symlink/hiệu năng của môi trường ảo trên NTFS.
Docker Desktop phải đang chạy. setup_wsl.sh cài Python, uv và các
dependency theo uv.lock. start_lab.sh kiểm tra Docker, build image
từ Dockerfile rồi chạy server trên loopback 127.0.0.1:8001.

Mở http://localhost:8001/ từ trình duyệt Windows.
Chọn 75 giây hoặc 5 phút, bấm Khởi động 3 thử nghiệm. Mỗi worker có
2.000 USD ảo. Nếu localhost forwarding không hoạt động, kiểm tra WSL
networking; không đổi server sang địa chỉ public.
Nếu chưa có Docker, vẫn có thể mở giao diện xem pilot đã lưu bằng:
    python3 qbk_lab/dashboard.py --port 8001
Không bấm khởi động live nếu Docker chưa hoạt động.

## 3. Kiểm thử và video

Trong WSL (đã chạy setup):

    bash local_setup/test_local.sh

Các unit test paper và worker không cần mạng. Kiểm thử 74 regression gốc
chạy riêng trong network namespace chỉ có loopback:

    bash local_setup/test_regression_wsl.sh

Nếu unshare bị hệ thống chặn, script dừng; không bỏ cách ly để chạy với
credentials thật. Workflow GitHub gốc có các bài test tương ứng.
Môi trường WSL thực tế có thể cần quyền sudo cho namespace.

Tùy chọn cài bộ browser test và quay demo (cần Internet, Docker, WSL):

    bash local_setup/setup_demo_wsl.sh
    bash local_setup/record_demo.sh

Video và báo cáo nằm tại ~/qbk-demo-video/. Script quay mới tự chạy
ba worker trong 75 giây và lưu kết quả thật, không ép có giao dịch.
MP4 được tạo từ WebM bằng ffmpeg nếu bản ghi thành công.

## 4. Thành phần và tải bổ sung

- src/, bots/, cookbook/, idl/, tools/: bot Chainstack gốc, cấu hình và công cụ.
- qbk/: paper dashboard 2.1, FPS monitor, replay, wallet address-only.
- qbk_lab/: Research Lab, worker, Dockerfile, dashboard và pilot 1 JSONL.
- demo/: script quay browser thật; tests/ và .github/workflows/: kiểm thử.
- pyproject.toml + uv.lock: danh mục và phiên bản dependency được khóa.
- .env.example: mẫu cấu hình; không dùng để thử paper, không chứa ví thật.
- LICENSE và tài liệu gốc đi kèm; tuân thủ giấy phép nguồn mở.

Bản ZIP chứa source + lockfile + script tạo môi trường, không chứa bộ cài
Python/Docker/WSL, image Docker tar, wheel cache, Chromium hoặc môi trường
.venv đã cài. Các công cụ và dependency được tải từ nguồn chính thức trong
lần thiết lập đầu; không phải gói cài đặt hoàn toàn offline.
Không cần tải Node.js hoặc React để chạy hai dashboard hiện tại.

Các API công khai dùng khi live paper: api.dexscreener.com,
api.geckoterminal.com. Có thể bị giới hạn, thiếu dữ liệu hoặc lặp giá.
Không dùng private key, seed phrase, API key hay mật khẩu trong demo.
Bot gốc có chức năng live riêng; KHÔNG chạy pump_bot với ví thật để thử.
Research Lab là nghiên cứu thuật toán theo nguồn giới hạn, không phải
LLM tự duyệt toàn Internet. Tiền ảo và PnL không phải giao dịch thật.
Hai dashboard chỉ dành cho máy local/private. Không mở port ra Internet.
Không có cam kết lợi nhuận hay 60 FPS trên mọi máy.

## 5. Chẩn đoán

    python3 --version
    docker info
    docker ps -a
    ss -ltnp | grep -E ':8000|:8001'

Nếu port đã dùng, dừng phiên server cũ bằng Ctrl+C tại đúng Terminal,
không xóa container không liên quan. Có thể chạy --port 8002 và mở URL
tương ứng. Không dùng chung .venv giữa Windows và WSL.
