# Phương pháp

Đánh giá phân tách bốn đại lượng. Chất lượng là độ khớp vùng nước theo pixel có nhãn. Độ mới là tuổi của kết quả tại thời điểm cần dùng. Truy xuất đúng là đối chiếu cùng nguồn, frame và thời điểm. Toàn vẹn là đối chiếu định danh và SHA-256 với mục đã ghi bền.

- Phân vùng. So ảnh đầy đủ và ảnh nén qua cùng model và cùng frame. Tách nhóm nguồn. Với tri-state dùng 0 cho nền, 255 cho nước và loại 127 khỏi mẫu số. Ghi IoU, recall và FPR trên pixel hợp lệ. SAM2 là mốc tham chiếu cạnh tranh trong chẩn đoán, không đóng vai trò nhãn thủ công.
- Ứng dụng. A0 phát, tua và xuất ảnh qua decoder. A1 thêm mask đúng khung. A2 thêm thông tin độ mới. A3 thêm lịch sử và gói xác minh. A4 dùng SQLite timestamp và cache ảnh làm đối chứng truy xuất mạnh. So theo cùng 36 mốc. Vòng tuần tự bắt đầu với cache ứng dụng rỗng. Vòng ngẫu nhiên giữ tiến trình và cache ứng dụng ấm. Cache hệ điều hành không xóa.
- Runtime. Đếm slot paint và ghép sai dựa theo lịch 25 FPS. Đếm ready tại receiver, durable do writer xác nhận và tuổi overlay tại paint riêng. Cấu hình nghiên cứu dùng hai luồng quan sát 720p và AI 5 Hz. Xem cả tỷ lệ thành công, phân vị và gián đoạn có kiểm soát.
- Mạng. Mô phỏng native sinh lịch nhận gói. Replay phát lại lịch đã đóng dấu, kiểm byte và dependency H.264 trước decode, rồi đưa frame thực qua hàng đợi inference. So LTE và NR theo block. Một block có hai lượt chạy tách nhau. Hai nhóm thử dùng lại lịch nhận cho mỗi RAT. Report giữ các baseline giảm tải.

## Công trình liên quan

- Sharma và cộng sự khảo sát giảm chi phí suy luận temporal trên UAV, gồm tập Floodwater. [IEEE JSTARS, DOI 10.1109/JSTARS.2026.3729310](https://doi.org/10.1109/JSTARS.2026.3729310)
- Reducto thực hiện lọc nội dung ở phía camera. [ACM SIGCOMM 2020, DOI 10.1145/3387514.3405874](https://doi.org/10.1145/3387514.3405874)
- ONVIF Analytics mô tả metadata có mốc thời gian đi cùng video. [Đặc tả ONVIF](https://www.onvif.org/specs/2206/Analytics.html)
- Virdis và cộng sự mô tả Simu5G cho mô phỏng user plane LTE và NR. [IEEE Access 2020, DOI 10.1109/ACCESS.2020.3028550](https://doi.org/10.1109/ACCESS.2020.3028550)

Cơ sở khoa học của đề tài là kiểm chứng các thành phần trên trong cùng workflow, có baseline cạnh tranh và tiêu chí có thể đếm lại. Các thí nghiệm hiện có chưa đủ chứng minh đóng góp thuật toán riêng.

