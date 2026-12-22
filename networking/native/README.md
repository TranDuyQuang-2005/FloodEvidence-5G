# Thiết lập native

Mã UDP và MappingProbe, cấu hình INI và topology NED được trích từ phép mô phỏng đối chứng LTE/NR. Mã C++ có thông báo LGPL-3.0-or-later từ nguồn. [Giấy phép](COPYING.LESSER) · [GPL nền](COPYING)

Cấu hình khớp topology, tải ứng dụng, seed và thời đoạn quan sát giữa hai RAT. Chạy trong shell OMNeT++ tương thích có INET, Simu5G và plugin được build tương ứng. [Khóa phiên bản](configs/versions.json) · [Simu5G upstream](https://github.com/Unipisa/Simu5G)

INI yêu cầu trace ứng dụng đã khóa với nội dung video và mask, cùng cấu hình cụ thể của từng lượt. Các đầu vào này và bản dựng simulator lịch sử phân phối riêng. Native chưa được chạy lại trong bản phát hành.

