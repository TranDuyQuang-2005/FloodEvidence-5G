# Thực nghiệm

| Thực nghiệm | Điều kiện khóa hoặc thiết kế | Dữ liệu kiểm tra |
|---|---|---|
| Truy xuất ứng dụng | 36 mốc thuộc ba đoạn của hai clip. So hai vòng và đối chứng SQLite. Xuất ZIP bằng đường browser thật với A3. | [Tác vụ](../experiments/results/application_tasks.csv), [Độ trễ](../experiments/results/application_latency.csv) |
| Pipeline | Hai luồng quan sát 720p, 25 FPS, AI 5 Hz, đệm 650 ms. 21.000 slot nghiên cứu. | [Bảng theo nguồn và lượt](../experiments/results/local_pipeline.csv), [protocol](../protocol/OPERATING_LOCK.json) |
| Replay LTE/NR | 3 tải × 2 nhóm seed 101/202 × 10 block × 2 RAT, hạn 1 giây. Phát lại trên máy có GPU, lịch nhận được tái sử dụng. | [60 cặp đã giảm cột](../experiments/results/lte_nr_runtime_pairs.csv), [Cấu hình lịch nhận](../networking/replay/configs/CLOSURE_LOCK.json) |
| Chất lượng AI | Hai nhóm 09/24, mỗi nhóm 15 frame. Version B0 đầy đủ, B1 nén và SAM2 so cùng tham chiếu AI hỗ trợ. Pixel 127 loại khỏi phép tính chính. | [Kết quả theo nguồn](../experiments/results/vision_agreement.csv), [Đánh đổi bytes và thời gian](../experiments/results/quality_compute.csv) |

Cấu hình mô phỏng native lịch sử dùng 5 UE đứng yên, 2 GHz, 50 RB, numerology 0, FDD, fixed LOS, không fading/shadowing và PF. Hai UE phát trong main cases. Horizon 12 giây với thời đoạn drain. Đối chứng lịch sử mô phỏng có 22 lượt gồm 2 smoke và 20 main. Nhiều baseline đạt đủ ở thành phần mạng trong phạm vi đó. Lợi thế 20/20 thuộc phép replay với tải AI cao ở receiver và không đồng nghĩa với kết quả mới của mô phỏng.

Chạy lại phép thống kê công khai bằng lệnh trong [hướng dẫn tái lập](REPRODUCIBILITY.md). Bảng dự án không chứa video, packet payload hoặc tệp thời gian có thông tin máy cá nhân. Cần tài sản ngoài repository để chạy toàn bộ replay.

