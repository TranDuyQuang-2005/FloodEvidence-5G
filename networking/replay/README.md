# Replay gói native và runtime

Các script bao gồm xác minh packet→access unit và actual decoder, kiểm hash thân gói, phát theo mốc RX, đưa frame qua queue GPU và tính utility. Luồng này dùng checkpoint P1_V3 và khác với demo M2. Các file JSON trong configs/ mô tả protocol.

Cần chuẩn bị cây lịch sử input/mvp05/ gồm body, cấu hình và TX/RX ledgers, kết quả native cùng models/P1_V3_best.pt theo hash của code/common.py. Bài tính mức khớp còn cần nhãn theo chỉ mục và cây mask lịch sử. Các file đầu vào ảnh/clip được phân phối riêng.

Thứ tự lệnh của lane khi đủ đầu vào là code/audit.py, code/replay.py, code/replay.py --receiver-sensitivity và code/measure.py, chạy bằng Python trong thư mục này. Các script thực sự gọi decoder và GPU. Lần phát hành này kiểm mã và kết quả lưu, không phát lại timed trace mới.

