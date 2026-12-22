# Thiết lập native

Mã UDP và MappingProbe, cấu hình INI và topology NED được trích từ phép mô phỏng đối chứng LTE/NR. Mã C++ có thông báo LGPL-3.0-or-later từ nguồn. [Giấy phép](COPYING.LESSER) · [GPL nền](COPYING)

Cấu hình khớp topology, tải ứng dụng, seed và thời đoạn quan sát giữa hai RAT. Chạy trong shell OMNeT++ tương thích có INET, Simu5G và plugin được build tương ứng. [Khóa phiên bản](configs/versions.json) · [Simu5G upstream](https://github.com/Unipisa/Simu5G)

INI yêu cầu trace ứng dụng đã khóa với nội dung video và mask, cùng cấu hình cụ thể của từng lượt. Các đầu vào này và bản dựng simulator lịch sử phân phối riêng. Native chưa được chạy lại trong bản phát hành.


Kiểm một cấu hình và các input đã khóa trước khi chọn chạy:

~~~bash
python -B run_case.py --native-root /path/to/isolated-case --sdk-root /path/to/sdk --case main_LTE_B0_S101 --check-only
~~~

Lệnh trên chỉ kiểm cấu hình và sự hiện diện của đầu vào. Khi đủ SDK và wrapper, bỏ --check-only để chạy trong thư mục output mới của workspace thí nghiệm cô lập.
