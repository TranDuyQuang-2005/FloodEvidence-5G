"""Bounded process-level background offered load for the controlled benchmark."""
import hashlib
from pathlib import Path
import sys,time

kind,ready,stop=sys.argv[1:]
out=Path(ready)
end=Path(stop)
if kind=='CPU':
    out.write_text('ready',encoding='utf-8')
    while not end.exists():
        hashlib.pbkdf2_hmac('sha256',b'loadgen',b'floodevidence',100000)
else:
    import torch
    torch.set_num_threads(1)
    a=torch.ones((1536,1536),dtype=torch.float16,device='cuda')
    b=torch.ones_like(a);c=torch.empty_like(a)
    torch.mm(a,b,out=c);torch.cuda.synchronize()
    out.write_text('ready',encoding='utf-8')
    while not end.exists():
        begin=time.perf_counter()
        while time.perf_counter()-begin<.025:
            for i in range(8):torch.mm(a,b,out=c)
            torch.cuda.synchronize()
        time.sleep(max(0.,.05-(time.perf_counter()-begin)))

