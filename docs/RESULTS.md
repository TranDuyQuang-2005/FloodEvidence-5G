# Kết quả

## Truy xuất và pipeline cục bộ

A3 đạt 72/72 lượt truy xuất đúng và 74/74 lượt xuất ZIP hợp lệ. Ở vòng ngẫu nhiên cache ấm, P95 của A3 là 623,50 ms, cao hơn 571,49 ms của A4 SQLite. Lợi ích quan sát được nằm ở provenance, độ mới và gói kiểm toàn vẹn. Các phép xuất ZIP ở hai nhánh thực hiện khối lượng công việc khác nhau.

Cấu hình nghiên cứu hai luồng quan sát 720p ghi 21.000/21.000 lượt paint, 0 mặt nạ sai khung và 4.200/4.200 kết quả sẵn sàng tại receiver trong 200 ms. P95 tuổi overlay trong lượt soak xấp xỉ 683 ms với đệm 650 ms. Kiểm thử phát hành là một lượt smoke riêng; số slot của nó được lưu trong biên nhận phát hành. [Đếm từ dữ liệu](../experiments/recount.py)

## LTE và NR

![Chênh lệch NR với LTE theo block](../assets/figures/lte_nr.png)

Trong 20 block tải AI cao, NR có thêm trung bình 43,9 và 47,0 bằng chứng đúng hạn 1 giây trên 300 yêu cầu ở hai nhóm. Khi lấy mẫu 5 Hz, LTE đạt 60/60 khung được chọn. Khi nén, LTE đạt 300/300. Hai nhóm tái sử dụng cùng lịch nhận theo RAT. Kết quả mô tả biến động runtime có điều kiện trên các lịch đó.

## AI và chất lượng truyền

| Nguồn | Chế độ | IoU | Recall | FPR nền |
|---|---|---:|---:|---:|
| 09 | Đầy đủ | 0,928 | 0,951 | 1,73% |
| 09 | Nén | 0,914 | 0,940 | 2,00% |
| 09 | SAM2 | 0,948 | 0,971 | 1,67% |
| 24 | Đầy đủ | 0,347 | 0,806 | 10,73% |
| 24 | Nén | 0,263 | 0,720 | 14,13% |
| 24 | SAM2 | 0,773 | 0,857 | 0,88% |

Các số trên là mức đồng thuận với tham chiếu AI hỗ trợ ở lớp visible water, trên pixel có nhãn 0/255. Nguồn 09 không có floodwater dương trong tham chiếu đã dùng. Nguồn 24 cho thấy lỗi nhầm nền tăng khi nén. Các checkpoint so ở bảng này thuộc thử nghiệm nhận, khác với checkpoint đang vận hành ở demo. Bài chấm M2 độc lập còn thiếu hai sự kiện hợp lệ, nên giữ M2 cho tích hợp hiện tại và chưa xác lập tính tổng quát.

![Đánh đổi dung lượng, SSIM và deadline](../assets/figures/quality_latency.png)

Dung lượng phụ thuộc nguồn. Ví dụ ở nguồn 09, H.264 đầy đủ và nén lần lượt khoảng 4,04 MB và 0,23 MB, SSIM trung bình 0,986 và 0,791 trong các cấu hình đã thử. Lấy mẫu 5 Hz giữ chất lượng hình ảnh của luồng đầy đủ nhưng chỉ phân tích 20% frame. [Độ khớp phân vùng](../experiments/results/vision_agreement.csv) · [Số đo trước khi vẽ](../experiments/results/quality_compute.csv)

