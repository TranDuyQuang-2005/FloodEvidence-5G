# FloodEvidence 5G

**Hệ thống hỗ trợ giám sát và đánh giá nhanh tình trạng ngập lụt từ hình ảnh UAV kết hợp trí tuệ nhân tạo và mạng 5G**

## Bài toán nghiên cứu

Khi hiện trường ngập lụt khó tiếp cận, ảnh UAV hỗ trợ quan sát từ xa. Người trực ban cần xác định ảnh đã ghi ở đâu và lúc nào, kết quả AI có còn tương ứng với khung đang xem hay không, và bằng chứng nào có thể truy xuất lại để bàn giao.

FloodEvidence 5G kiểm chứng một quy trình tích hợp gồm quan sát hai luồng UAV, đánh dấu vùng nước nhìn thấy, theo dõi độ mới của phân tích và xuất bằng chứng có thể kiểm tra. Câu hỏi nghiên cứu là kiến trúc này giữ được độ mới và khả năng truy xuất đến mức nào khi tải xử lý, chế độ truyền hoặc tình trạng lưu trữ thay đổi. Các kỹ thuật phân vùng, truyền thích nghi và metadata theo khung có tiền lệ. Đóng góp của dự án nằm ở tích hợp hệ thống và thiết kế đối chứng có thể kiểm tra. [Phương pháp và công trình liên quan](docs/METHODOLOGY.md)

## Kiến trúc và nguyên mẫu

![Hai luồng quan sát và bằng chứng](assets/architecture/dataflow.png)

Luồng quan sát mã hóa H.264 và phát liên tục. Luồng bằng chứng lấy mẫu ảnh, suy luận MobileNetV3-small + FPN và đóng gói mask cùng định danh nguồn, frame và timestamp. Máy nhận ghép đúng ảnh và mask, theo dõi tuổi kết quả và ghi biên nhận lưu trữ. Giao diện bốn trang hỗ trợ giám sát, đối chiếu ảnh gốc, ghi chú, truy xuất và xuất ZIP. Kết nối demo chạy qua loopback với hai clip UAV đã ghi. [Kiến trúc chi tiết](docs/ARCHITECTURE.md)

| Tổng quan | Giám sát hiện trường |
|---|---|
| ![Tổng quan](assets/screenshots/01_OVERVIEW.png) | ![Giám sát](assets/screenshots/02_FIELD.png) |
| Lịch sử bằng chứng | Thông tin hệ thống |
| ![Lịch sử](assets/screenshots/03_HISTORY.png) | ![Hệ thống](assets/screenshots/04_SYSTEM.png) |

Ảnh chụp từ giao diện đang chạy. Các vùng chứa pixel UAV và mặt nạ dẫn xuất được che trong bản công khai.

## Kết quả

| Phép thử | Kết quả | Phạm vi |
|---|---|---|
| Truy xuất và bàn giao | 72/72 lượt đúng và 74/74 gói hợp lệ. P95 truy xuất khi cache ấm khoảng 624 ms, đối chứng SQLite khoảng 571 ms | 36 mốc thuộc ba phân đoạn của hai clip. |
| Pipeline cục bộ | 21.000/21.000 lượt paint, 0 sai ghép. 4.200/4.200 cặp sẵn sàng tại máy nhận trong 200 ms. P95 tuổi lớp phủ khi hiển thị khoảng 683 ms | Cấu hình nghiên cứu hai luồng quan sát 720p, 25 FPS và AI 5 Hz. |
| Phát lại LTE/NR | NR có nhiều cặp xong trong 1 giây hơn ở 20/20 block tải cao, trung bình tăng 43,9 và 47,0 trên 300 yêu cầu | Hai nhóm thử dùng lại lịch nhận của mỗi RAT. LTE đạt hạn cho 60/60 khung lấy mẫu 5 Hz hoặc 300/300 khung ở cấu hình nén. |
| Đối chiếu phân vùng | IoU với tham chiếu AI hỗ trợ của video đầy đủ là 0,928 ở nguồn 09 và 0,347 ở nguồn 24. Video nén đạt 0,914 và 0,263 | Phân vùng nước nhìn thấy, 30 khung và loại pixel chưa chắc. Chưa có kiểm định tổng quát độc lập. |

Hai mốc sẵn sàng ở máy nhận và khi hiển thị có định nghĩa riêng. Kết quả LTE/NR phản ánh các lần phát lại lịch đã thử và chưa phân lập hiệu ứng riêng của RAT ngoài thực địa. [Kết quả, biểu đồ và sai lệch](docs/RESULTS.md) · [Giới hạn](docs/LIMITATIONS.md)

## Chạy và tái lập

Bản phát hành giữ mã frontend, backend và pipeline thực. Hai clip và checkpoint đã khóa phải được chuẩn bị riêng để chạy demo GPU. Cần Windows 64-bit, Python 3.10, PyTorch CUDA và FFmpeg có libx264. Báo cáo kiểm thử dùng RTX 4050 Laptop GPU và Chromium.

~~~powershell
# Đếm lại các số liệu đã công bố từ bảng thực nghiệm trong repository.
python -B experiments/recount.py

# Ví dụ trên máy đã có thư mục chứa đầu vào hợp lệ.
pwsh -NoProfile -File ./START_DEMO.ps1 -InputRoot C:/research/floodevidence-inputs -PrepareThumbnails
~~~

Mở địa chỉ loopback do launcher in ra. [Cài đặt, đường dẫn, SHA-256 và kiểm thử](docs/REPRODUCIBILITY.md) · [Nguồn dữ liệu](docs/DATA_SOURCES.md) · [Thiết kế thực nghiệm](docs/EXPERIMENTS.md)

## Nhóm nghiên cứu

- Trần Duy Quang — Trường Đại học Công Thương TP. Hồ Chí Minh.

## Thông tin dự án

FloodEvidence 5G là đề tài nghiên cứu ứng dụng tham gia REV WIC 2026, chủ đề đổi mới sáng tạo trong ứng dụng công nghệ 5G. [Trang chương trình](https://revwic.vn/)


