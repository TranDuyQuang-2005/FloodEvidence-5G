# Checkpoint

Checkpoint demo là M2 (P1_V2) dùng MobileNetV3-small + FPN. Loader dùng weights_only và strict state dict. [Kiến trúc](../code/water_model.py) · [SHA-256 và đường dẫn](../protocol/RELEASE_INPUT_LOCK.json)

Checkpoint P1_V3 dùng trong các đối chứng nhận khác, có hash trong [mã replay](../networking/replay/code/common.py). Tệp weights cần quyền sử dụng riêng. Bản công khai không phân phối weights.

