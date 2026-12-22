import time
import numpy as np
import torch
import torch.nn.functional as F
from common import R, CHECKPOINT, sha
from frozen_model import FloodFPN

clock = time.perf_counter

class Model:
    def __init__(self, warm):
        begin = clock()
        torch.set_num_threads(2)
        assert torch.cuda.is_available(), 'CUDA required for the matched GPU experiment'
        self.device = 'cuda'
        path = R / 'models/P1_V3_best.pt'
        assert sha(path) == CHECKPOINT
        self.net = FloodFPN(False).eval().to(self.device)
        self.net.load_state_dict(torch.load(path, map_location=self.device, weights_only=True)['model'])
        torch.cuda.synchronize()
        self.profile = {'model_init_s': clock() - begin, 'warmups': []}
        self.warm(warm)

    def legacy_fp32_warmup(self):
        start = clock()
        with torch.inference_mode():
            self.net(torch.zeros(1,3,720,1280,device=self.device))
        torch.cuda.synchronize()
        self.profile['legacy_fp32_warmup_s'] = clock()-start

    def warm(self, count):
        sample = np.zeros((720, 1280, 3), dtype=np.uint8)
        for _ in range(count):
            _, timings = self.predict(sample)
            self.profile['warmups'].append(timings)

    def predict(self, rgb):
        start = clock()
        host = torch.from_numpy(rgb.copy()).permute(2, 0, 1).unsqueeze(0).float().div_(255)
        prepared = clock()
        device = host.to(self.device)
        torch.cuda.synchronize()
        uploaded = clock()
        # Record CUDA events on the stream and wall time around enqueue/synchronization.
        start_event = torch.cuda.Event(enable_timing=True)
        end_event = torch.cuda.Event(enable_timing=True)
        start_event.record()
        with torch.inference_mode(), torch.amp.autocast('cuda', dtype=torch.float16):
            logits = self.net(device)
            probabilities = F.interpolate(logits.float(), size=rgb.shape[:2], mode='bilinear',
                                          align_corners=False).sigmoid()[0, 0]
            positive = probabilities >= .5
            confidence = torch.stack(((probabilities * positive).sum(), positive.sum()))
        end_event.record()
        enqueued = clock()
        end_event.synchronize()
        finished = clock()
        mask = positive.cpu().numpy()
        confidence_sum, pixels = confidence.cpu().tolist()
        copied = clock()
        return mask, dict(inference_wall_s=copied-start, cpu_preprocess_s=prepared-start,
                          host_to_device_s=uploaded-prepared, host_enqueue_s=enqueued-uploaded,
                          host_gpu_sync_wait_s=finished-enqueued,
                          cuda_stream_s=start_event.elapsed_time(end_event)/1000,
                          device_to_host_s=copied-finished,
                          positive_mean_confidence=confidence_sum/pixels if pixels else None)
