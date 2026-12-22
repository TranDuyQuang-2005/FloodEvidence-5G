# Kiểm thử bản phát hành

- Kiểm tra đầu vào và môi trường bằng launcher. 44 mục khớp SHA-256, hai clip H.264 giải mã được, và phép tính CUDA trên RTX 4050 Laptop GPU trả kết quả đúng.
- Dựng lại 537 JPEG từ clip cục bộ. RGB được đối chiếu với manifest trước khi tạo JPEG. Từng JPEG khớp SHA-256 đã khóa.
- Smoke test Chromium 151.0.7922.34 chạy trên bản staging với hai clip thật và checkpoint M2. Kết thúc phiên, trình duyệt ghi 493/500 slot paint mỗi nguồn và 0 lỗi JavaScript. Bốn trang, ghi chú và xuất ZIP được test. Gói xuất có một bằng chứng và qua kiểm tra CRC, hash và geometry.
- Smoke test trên chỉ kiểm chức năng của bản phát hành. Nó có 7 slot chưa paint mỗi nguồn và giữ kết quả này riêng với phép thử cấu hình nghiên cứu 21.000 slot.
- Đếm lại kết quả theo artifact đã lưu. Kết quả truy xuất, số gói và kết quả LTE/NR khớp với báo cáo hiện hành.
- Điều chỉnh phát hành gồm đường dẫn đầu vào, dựng lại cache theo manifest, và loader M2 gọi lại đúng kiến trúc và quy trình load weights hiện hành. Mã frontend dùng nguyên bản. Những chức năng cần tệp video dự phòng, trace hoặc mask ngoài clone chỉ chạy khi người dùng chuẩn bị tài sản tương ứng.


- Đã chạy kiểm liên kết gói và dữ liệu lưu trữ theo SHA-256 với tài sản cục bộ cho 22 lượt native lưu trữ, gồm 11 cặp, 2.000 H.264/mask units và 163.014 sự kiện gói. Kiểm toán này đọc và đối chiếu dữ liệu đã lưu. Phát lại theo thời gian và chạy Simu5G nằm ngoài phép kiểm này.

