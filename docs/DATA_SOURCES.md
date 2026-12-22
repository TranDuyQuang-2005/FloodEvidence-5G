# Dữ liệu, nhãn và quyền sử dụng

| Nguồn | Mô tả và vai trò | Phát hành |
|---|---|---|
| Floodwater, DECIDE/UGent | Video UAV xiên tại Bỉ. Nhãn video do SAM2 tạo. Bộ 700 cặp ảnh có nhãn thủ công được tác giả công bố riêng. Hai clip đã khóa dùng cho demo, các nhóm 09/24 dùng trong phép chẩn đoán khác. | Tác giả công bố GPLv3 cho code và dữ liệu. Bản này chỉ giữ nguồn, định danh, hash và ảnh giao diện đã che pixel UAV; dữ liệu gốc lấy từ nhà xuất bản. |
| FloodNet | Ảnh UAV sau Harvey, ontology nhiều lớp. Dùng trong phát triển lịch sử và ảnh hưởng đến checkpoint ban đầu. Harvey đã thấy trong nghiên cứu. | CDLA-Permissive-1.0 trong nguồn tác giả đã dùng. Không phân phối bản từ các mirror có tuyên bố khác. |
| Nhãn AI hỗ trợ | 30 frame từ 09/24 được rà trong dự án. Nhãn tri-state 0/127/255 theo hai lớp visible water và floodwater. | Chỉ công bố tổng hợp đo mức đồng thuận. Chưa có xác nhận độc lập của người gán nhãn cho bộ này. |
| Lịch nhận LTE/NR | Dữ liệu sinh từ Simu5G, được đưa theo thời gian vào receiver thực. | Công bố mã tái hiện và bảng tổng hợp. Thân gói chứa video/mask và các ledger nội bộ nằm ngoài repository. |

- Floodwater và bộ thủ công. [DECIDE/UGent](https://decide.ugent.be/datasets/floodwater/) · [Repository của tác giả](https://github.com/decide-ugent/floodwater-dataset)
- FloodNet. [DOI 10.1109/ACCESS.2021.3090981](https://doi.org/10.1109/ACCESS.2021.3090981) · [Nguồn tác giả](https://github.com/BinaLab/FloodNet-Supervised_v1.0)
- Ứng viên Florence chưa đủ cặp RGB UAV/mask hợp lệ trong tài sản đã kiểm. Jiujiang có catalogue nhưng chưa đọc được chính xác cặp để kiểm geometry và sự kiện. [DeepFlood](https://doi.org/10.6084/m9.figshare.28328339) · [Jiujiang](https://www.scidb.cn/en/detail?dataSetId=548448cdcb0747b49977147ace3813c6)

Ghi nguồn UAV cho DECIDE/UGent, VMM và Flanders Hydraulics Research. Kiểm tra quyền phù hợp với mục đích sử dụng trước khi bổ sung dữ liệu hoặc checkpoint. Nguồn công bố và tình trạng nhãn không tự xác lập tính tổng quát cho các sự kiện UAV mới.

