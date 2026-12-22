# Cài đặt và tái lập

## Môi trường và đầu vào

Kiểm thử trên Windows 64-bit và Python 3.10 với PyTorch 2.13.0 CUDA 12.6, torchvision 0.28.0, OpenCV 4.13.0.90, Pillow 11.2.1. FFmpeg và FFprobe trên PATH phải có bộ mã hóa libx264. Trình duyệt cần WebCodecs và H.264. Chromium của Playwright được dùng cho kiểm thử tự động. Kiểm tra môi trường tương ứng trước khi chạy.

~~~powershell
python -m pip install -r requirements.txt
~~~

Tài sản ngoài repository gồm đúng hai clip UAV 25 FPS và checkpoint M2. [Bảng đường dẫn và SHA-256](../protocol/RELEASE_INPUT_LOCK.json) ghi các mục root=workspace. Chuyển các mục đó vào một thư mục đầu vào được phép sử dụng, giữ đường dẫn tương đối trong bảng. Mặc định là thư mục local_inputs/ trong clone. Đặt biến môi trường FLOODEVIDENCE_INPUT_ROOT hoặc tham số -InputRoot để dùng kho riêng. Repository không cài tự động dataset, checkpoint hoặc SDK.

~~~powershell
pwsh -NoProfile -File ./START_DEMO.ps1 -InputRoot C:/research/floodevidence-inputs -PrepareThumbnails -CheckOnly
pwsh -NoProfile -File ./START_DEMO.ps1 -InputRoot C:/research/floodevidence-inputs
~~~

Lệnh đầu kiểm hash, CUDA, codec, hai clip, rồi tái tạo 537 JPEG từ RGB đã khóa, mỗi tệp đều được đối chiếu SHA-256. Lệnh thứ hai khởi động backend loopback tại cổng mặc định 8796. Mở địa chỉ in ra, bấm bắt đầu và xem bốn trang. Logs, runs, cache và các tệp xuất ở bản clone. Mục bản ghi dự phòng chỉ hoạt động nếu chủ máy đặt bản ghi đã được phép sử dụng vào recorded/FLOODEVIDENCE_8784_BAN_GHI.mp4.

## Kiểm thử và đối chiếu kết quả

~~~powershell
python -B experiments/recount.py
python -B experiments/figures.py
python -m pip install playwright==1.62.0
python -m playwright install chromium
$env:FLOODEVIDENCE_INPUT_ROOT = 'C:/research/floodevidence-inputs'
python -B tests/smoke_demo.py
~~~

Hai lệnh đầu chỉ dùng bảng đo trong repository. Smoke test dùng cổng 8796, yêu cầu launcher không chạy đồng thời trên cổng này và cache đã dựng. Test phát hai video thật, kiểm bốn trang, thêm ghi chú, xuất ZIP qua browser rồi đối chiếu hash và geometry tệp. Đây là smoke test tích hợp, không thay thế benchmark 21.000 slot của cấu hình nghiên cứu.

## Mô phỏng và tái hiện nhận gói

[Native](../networking/native/README.md) mô tả NED, INI, mã UDP và phiên bản SDK lịch sử. [Replay](../networking/replay/README.md) ghi cấu trúc đầu vào, checkpoint khác với demo và các lệnh lịch sử phụ thuộc trên tài sản quyền công bố. Các nguồn phụ thuộc nằm ngoài clone. Không có lượt Simu5G hoặc timed replay mới trong lần phát hành này.


