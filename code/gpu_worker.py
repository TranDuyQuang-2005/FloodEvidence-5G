"""Persistent single-GPU inference process, with round-trip input checksum."""
import multiprocessing as mp
from multiprocessing.shared_memory import SharedMemory
from threading import Lock
from time import perf_counter
from common import sha
QPC=perf_counter
CAPACITY=1920*1080*3
class Worker:
    def __init__(self,device='cuda'):
        self.device=device;self.mem=SharedMemory(create=True,size=CAPACITY)
        self.startup=None;self.lock=Lock();self.started=QPC()
        ctx=mp.get_context('spawn');self.link,remote=ctx.Pipe()
        self.proc=ctx.Process(target=serve,args=(remote,self.mem.name,device),name='FloodEvidence-M2-'+device,daemon=True)
        self.proc.start();remote.close()
    def ready(self):
        if not self.link.poll(80):raise TimeoutError('GPU worker READY timed out')
        self.startup=self.link.recv()
        assert self.startup['type']=='READY',self.startup
        return self.startup
    def infer(self,r,pixels,ai_width,ablation=None,optimized=False):
        r['ipc_stage_begin']=QPC()
        b=memoryview(pixels).cast('B')
        h=sha(b)
        use_shm=ablation!='copied_ipc'
        if use_shm:self.mem.buf[:len(b)]=b
        r['ipc_stage_copy_end']=QPC()
        cfg=dict(type='JOB',input_h=pixels.shape[0],input_w=pixels.shape[1],ai_width=ai_width,len=len(b),hash=h,
                 bytes=None if use_shm else bytes(b),alloc=ablation=='alloc',optimized=optimized,identity=(r['source'],r['chunk'],r['frame'],r['media_pts_s']))
        with self.lock:
            self.link.send(cfg);r['ipc_sent']=QPC()
            if not self.link.poll(15):raise TimeoutError('worker IPC timed out')
            z=self.link.recv()
        r['ipc_result']=QPC()
        assert z['type']=='RESULT',z
        assert z['input_hash']==h and z['identity']==cfg['identity']
        data=z.pop('mask_bits');r.update(z['timings'],inference_input_sha256=h)
        return data,z['model_sha256']
    def shutdown(self,kill=False):
        if self.proc.is_alive():
            if not kill:
                try:self.link.send({'type':'STOP'})
                except (OSError,EOFError):pass
                self.proc.join(5)
            if self.proc.is_alive():self.proc.terminate();self.proc.join(5)
        self.link.close()
        self.mem.close();self.mem.unlink()
def serve(link,name,device):
    import cv2,torch,numpy as np
    from PIL import Image
    import torch.nn.functional as F
    startup_import=QPC()
    import vision_bridge as vis
    cv2.setNumThreads(1);torch.set_num_threads(2)
    gpu=(device=='cuda')
    net,_,version=vis.model('M2',device)
    loaded=QPC()
    mem=SharedMemory(name=name);pre={}
    def forward(raw,iw,alloc,optimized=False):
        sh,sw=raw.shape[:2];oh=round(iw*sh/sw)
        p=QPC()
        resized=Image.fromarray(raw).resize((iw,oh),Image.Resampling.BILINEAR)
        resize=np.asarray(resized) if optimized else np.array(resized)
        q=QPC()
        if gpu and not alloc:
            key=(iw,oh)
            if key not in pre:
                pre[key]=(torch.empty((oh,iw,3),dtype=torch.uint8,pin_memory=True),
                          torch.empty((oh,iw,3),dtype=torch.uint8,device=device),
                          torch.empty((oh,iw,3),dtype=torch.float32,device=device))
            pinned,d8,x=pre[key]
            np.copyto(pinned.numpy(),resize)
            d8.copy_(pinned,non_blocking=True);x.copy_(d8);x.mul_(1/255)
        else:x=torch.from_numpy(resize).to(device,dtype=torch.float32).div_(255)
        if gpu and not optimized:torch.cuda.synchronize()
        h=QPC()
        if gpu:
            start=torch.cuda.Event(enable_timing=True);end=torch.cuda.Event(enable_timing=True);start.record()
        logits=net(x.permute(2,0,1)[None].contiguous())
        if gpu:
            end.record()
            if not optimized:end.synchronize()
        v=QPC()
        pred=F.interpolate(logits,size=(sh,sw),mode='bilinear',align_corners=False)[0,0]>=0
        if gpu and not optimized:torch.cuda.synchronize()
        if gpu and optimized:
            # Reuse a pinned output buffer. One event synchronizes after ordered copy.
            key=('mask',sh,sw)
            if key not in pre:pre[key]=torch.empty((sh,sw),dtype=torch.bool,pin_memory=True)
            dst=pre[key];dst.copy_(pred,non_blocking=True)
            completed=torch.cuda.Event(enable_timing=True);completed.record();completed.synchronize()
            m=QPC();mask=dst.numpy();d=m
        else:
            m=QPC();mask=pred.cpu().numpy();d=QPC()
        bits=np.packbits(mask,axis=None).tobytes()
        finish=QPC()
        return bits,dict(resize_ms=(q-p)*1000,h2d_ms=(h-q)*1000,
            gpu_ms=start.elapsed_time(end) if gpu else None,model_wall_ms=(v-h)*1000,postprocess_ms=(m-v)*1000,
            d2h_ms=(d-m)*1000,packbits_ms=(finish-d)*1000,worker_done=finish)
    try:
        with torch.inference_mode():
            for dims in ((1280,720),(1920,1080)):
                x=np.zeros((dims[1],dims[0],3),np.uint8)
                for width in (640,960):
                    for alloc in (False,True):forward(x,width,alloc)
                    forward(x,width,False,True)
            link.send(dict(type='READY',pid=mp.current_process().pid,version=version,import_end=startup_import,
                           model_load_end=loaded,ready_qpc=QPC(),gpu=device,
                           gpu_allocated_mib=torch.cuda.memory_allocated()/2**20 if gpu else 0))
            while True:
                r=link.recv()
                if r['type']=='STOP':break
                at=QPC()
                shape=r['input_h'],r['input_w'],3
                if r['bytes'] is not None:buf=r['bytes']
                else:buf=mem.buf[:r['len']]
                assert sha(buf)==r['hash']
                x=np.frombuffer(buf,np.uint8).reshape(shape)
                mask,times=forward(x,r['ai_width'],r['alloc'],r.get('optimized',False));del x,buf
                link.send(dict(type='RESULT',mask_bits=mask,model_sha256=version,input_hash=r['hash'],identity=r['identity'],
                               timings=times|dict(worker_begin=at,process_identity=mp.current_process().pid)))
    except EOFError:pass
    except Exception as e:
        try:link.send(dict(type='ERROR',exception=repr(e)))
        except (EOFError,OSError):pass
        raise
    finally:
        mem.close();link.close()
