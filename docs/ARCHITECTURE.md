# Kiến trúc và hợp đồng dữ liệu

Hai video UAV ghi sẵn đi qua bộ phát định nhịp 25 FPS. Bộ mã hóa FFmpeg/libx264 tạo H.264, đọc FLV để lấy access unit và cấp luồng HTTP trên TCP loopback cho trình duyệt. HTML, CSS và JavaScript thuần dùng WebCodecs để giải mã và canvas để vẽ. Máy chủ dùng Python ThreadingHTTPServer.

Đường phân tích tách khỏi luồng quan sát. Worker CUDA giữ checkpoint MobileNetV3-small + FPN và nhận RGB theo lịch 5 Hz qua shared memory. M2 dùng đầu vào rộng 960 px giữ tỷ lệ. Logit nội suy về kích thước ảnh rồi phân ngưỡng tại 0. Định danh ghép gồm nguồn, phân đoạn, frame, PTS. Worker phản hồi kèm SHA-256 RGB. Mặt nạ được packbit và đi cùng bản ghi bằng chứng.

Máy nhận giữ hàng đợi có giới hạn. Sau khi đủ ảnh và mask cùng định danh, bản ghi lần lượt có mốc ready và durable. ACK của writer sau khi ghi bền phát sinh sự kiện timeline tăng dần. Thumbnail kiểm RGB SHA, mask SHA và hash gói. Xem chi tiết và ZIP kiểm lại tệp nguồn của bằng chứng. Ghi chú UI là thao tác rà soát, không phải xác nhận nhãn hoặc nghiệp vụ.

Frontend có bốn trang. Luồng hình ảnh tiếp tục theo lịch khi AI chậm hoặc có sự cố trong phạm vi kiểm thử. Thời điểm dự kiến lấy frame, thời điểm ready, thời điểm durable và mốc paint trong browser là các sự kiện riêng. PTS là đồng hồ media. Các khoảng tuổi dùng đồng hồ monotonic và mốc đồng bộ mà bài thử ghi lại.

| Thành phần | Mã |
|---|---|
| Mã hóa và đọc video | [sender.py](../code/sender.py), [flv.py](../code/flv.py), [receiver.py](../code/receiver.py) |
| Suy luận | [gpu_worker.py](../code/gpu_worker.py), [water_model.py](../code/water_model.py) |
| Ghép và lưu | [evidence_lane.py](../code/evidence_lane.py), [persistence_worker.py](../code/persistence_worker.py) |
| HTTP, timeline và export | [recovery_server.py](../code/recovery_server.py), [final_server.py](../code/final_server.py), [evidence.js](../demo/evidence.js) |
| Trình phát | [player.js](../demo/player.js) |

