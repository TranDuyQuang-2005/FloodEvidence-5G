# Replay gói native và runtime

Các script bao gồm xác minh packet→access unit và actual decoder, kiểm hash thân gói, phát theo mốc RX, đưa frame qua queue GPU và tính utility. Luồng này dùng checkpoint P1_V3 và khác với demo M2. Các file JSON trong configs/ mô tả protocol.

Đặt FLOODEVIDENCE_ARCHIVE_ROOT trỏ tới thư mục được phép sử dụng chứa hai cây mvp_05 và mvp_05_1, mỗi cây có CHECKSUMS.sha256. Đặt bản sao mvp_05_1/models/P1_V3_best.pt vào models/P1_V3_best.pt trong thư mục replay và đối chiếu hash trong code/common.py. Lệnh audit.py lấy đúng body, cấu hình, TX/RX ledgers và kết quả native từ hai cây này vào input/ cục bộ. Phép tính mức khớp còn dùng các mask theo chỉ mục từ mvp_05. Repository công khai chỉ bao gồm mã, cấu hình và bảng kết quả.

Thứ tự lệnh của lane khi đủ đầu vào là code/audit.py, code/replay.py, code/replay.py --receiver-sensitivity và code/measure.py, chạy bằng Python trong thư mục này. Các script thực sự gọi decoder và GPU. Lần phát hành này kiểm mã và kết quả lưu, không phát lại timed trace mới.


