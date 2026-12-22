"""Actual framed TCP, H.264 decoder, inference, serialization and durable writer."""
import socket,struct,subprocess,os,zlib
from queue import Queue,Full
from threading import Thread,Event,Lock
from collections import OrderedDict
from io import BytesIO,BufferedReader
import numpy as np
from PIL import Image
from common import *
from sender import N
HEADER=struct.Struct('!II32s')
END=0xffffffff
class Receiver:
    def __init__(self,out,key,stage,on_rgb,decoder_kind,optimize=False,observer=None,interruption=None,paced=False):
        self.out=out;self.key=key;self.stage=stage;self.on_rgb=on_rgb;self.decoder_kind=decoder_kind
        self.fate=Queue();self.meta={};self.ready=Event();self.error=[];self.done=Event();self.started={}
        self.port=None;self.shapes=None;self.rows=[];self.optimize=optimize
        self.input=Queue(32 if paced or interruption else 8)
        self.observer=observer;self.interruption=interruption;self.preview_aus={}
    def start(self,w,h):
        self.shapes=(w,h)
        self.out.mkdir(parents=True,exist_ok=True)
        server=socket.socket();server.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        server.bind(('127.0.0.1',0));server.listen(1)
        self.tx=socket.create_connection(server.getsockname(),timeout=20);self.tx.settimeout(20)
        self.tx.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1);self.rx,_=server.accept();server.close()
        if self.optimize:
            self.tx.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,4*1024*1024)
            self.rx.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,4*1024*1024)
        self.started['tcp_ready']=clock()
        codec='h264' if self.stage=='R0' else 'flv'
        a=['ffmpeg','-hide_banner','-v','error','-probesize','32','-analyzeduration','1','-fpsprobesize','0','-flags','low_delay']
        if self.stage!='R0':a+=['-fflags','+noparse+nofillin']
        if self.decoder_kind.startswith('NVDEC'):a+=['-hwaccel','cuda','-hwaccel_output_format','cuda']
        a+=['-threads','1','-f',codec,'-i','pipe:0']
        if self.decoder_kind.startswith('NVDEC'):
            filt='hwdownload,format=nv12'
            if self.decoder_kind=='NVDEC_CANON':filt+=',format=yuv420p'
            a+=['-vf',filt]
        a+=['-threads','1','-pix_fmt','rgb24','-fps_mode','passthrough','-f','rawvideo','pipe:1']
        self.started['decoder_launch_start']=clock()
        self.log=(self.out/'DECODER_STDERR.log').open('wb')
        if self.optimize:
            from process_pipe import popen
            self.proc=popen(a,stderr=self.log)
        else:self.proc=subprocess.Popen(a,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,bufsize=0,creationflags=FLAGS)
        self.started['decoder_launch_end']=clock();dump(self.out/'DECODER_ARGS.json',a)
        self.send_first=True
        self.feeder=Thread(target=self._guard,args=(self.receive,));self.feeder.start()
        if self.optimize:
            self.decoder_pipe=Thread(target=self._guard,args=(self.write_decoded_input,));self.decoder_pipe.start()
        self.puller=Thread(target=self._guard,args=(self.decode,));self.puller.start()
    def _guard(self,fn):
        try:fn()
        except BaseException as e:
            self.error.append(f'{fn.__name__}: {type(e).__name__}: {e}');self.ready.set();self.done.set()
    def submit(self,r,wire,raw,prefix):
        if self.stage=='R0':body=raw
        else:body=b''.join(prefix)+wire if self.send_first else wire
        self.send_first=False
        i=r['coded_index'];self.meta[i]=r
        if self.observer and not r['warm']:self.preview_aus[i]=raw
        h=sha(body);r.update(tcp_app_bytes=len(body)+HEADER.size,tcp_payload_sha256=h,tx_start=clock())
        self.tx.sendall(HEADER.pack(i,len(body),bytes.fromhex(h))+body)
        r['tx_end']=clock()
    def send_end(self):
        self.tx.sendall(HEADER.pack(END,0,bytes(32)));self.tx.shutdown(socket.SHUT_WR);self.tx.close()
    def receive(self):
        with self.rx,self.rx.makefile('rb',buffering=65536 if self.optimize else 0) as io:
            i=0
            while True:
                packet=exact(io,HEADER.size)
                if not packet:break
                idx,n,digest=HEADER.unpack(packet)
                if idx==END:break
                assert idx==i and n>0
                body=exact(io,n);received=clock()
                assert len(body)==n and sha(body)==digest.hex()
                r=self.meta.pop(idx)
                assert r['tcp_payload_sha256']==digest.hex()
                r.update(rx_complete=received,rx_verified=clock());i+=1
                if self.observer and not r['warm']:
                    self.observer(r,self.preview_aus.pop(idx))
                if self.optimize:
                    r['decoder_queue_depth']=self.input.qsize();self.input.put((r,body),timeout=12)
                else:self.feed(r,body)
        if self.optimize:self.input.put(None,timeout=12)
        else:self.proc.stdin.close();self.fate.put(None)
    def feed(self,r,body):
        if self.interruption:
            remaining=self.interruption()
            if remaining:
                start=clock();sleep(remaining);r['receiver_feed_fault_ms']=(clock()-start)*1000
        r['decoder_feed_start']=clock();self.fate.put(r)
        left=memoryview(body)
        while left:
            n=self.proc.stdin.write(left)
            if not n:raise RuntimeError('decoder input pipe broke')
            left=left[n:]
        r['decoder_feed_end']=clock()
    def write_decoded_input(self):
        with self.proc.stdin:
            while True:
                u=self.input.get(timeout=25)
                if u is None:break
                self.feed(*u)
        self.fate.put(None)
    def decode(self):
        w,h=self.shapes
        stdout=BufferedReader(self.proc.stdout,65536) if self.optimize else self.proc.stdout
        while True:
            r=self.fate.get(timeout=30)
            if r is None:break
            data=exact(stdout,w*h*3);end=clock()
            if len(data)!=w*h*3:raise RuntimeError(f'decoder frame missing coded {r["coded_index"]}')
            r.update(decoder_ready=end,receiver_rgb_sha256=sha(data),decoder_rgb_verified=clock())
            if r['warm']:
                if not self.ready.is_set():
                    self.started['first_warm_rgb']=end;self.ready.set()
                continue
            self.rows.append(r)
            self.on_rgb(r,data)
        assert not stdout.read(1),'Unexpected extra RGB'
        self.done.set()
    def finish(self):
        self.send_end();self.feeder.join(40);self.puller.join(40)
        if self.optimize:self.decoder_pipe.join(15)
        if self.proc.poll() is None:
            try:self.proc.wait(timeout=12)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait();self.error.append('decoder timeout')
        if self.proc.returncode:self.error.append(f'exit {self.proc.returncode}')
        self.log.close()
        dump(self.out/'DECODER_STARTUP.json',dict(self.started,errors=self.error))

class Evidence:
    def __init__(self,out,stage,hrz,args,vis,shape_for,preview=None):
        self.out=out;self.stage=stage;self.hrz=hrz;self.args=args;self.vis=vis
        self.batch=Queue(2);self.serial=Queue(2);self.disk=Queue(16);self.memory=OrderedDict()
        self.error=[];self.threads=[];self.lock=Lock();self.shape_for=shape_for
        self.schedule=set(frames(N,hrz));self.status={};self.preview=preview
    def add(self,r,data):
        r['requested']=r['index'] in self.schedule
        if self.preview:self.preview.source(r,data)
        if not r['requested']:return
        if self.preview and self.preview.paused():r['evidence_status']='DEMO_AI_PAUSED';return
        r['rgb_enqueue']=clock();r['infer_queue_depth']=self.batch.qsize();r['evidence_status']='QUEUED'
        try:self.batch.put_nowait((r,data))
        except Full:r['evidence_status']='AI_QUEUE_DROP'
    def process(self,job):
        r,data=job
        w,h=r['width'],r['height']
        return r,self.vis.infer(self.args,np.frombuffer(data,np.uint8).reshape(h,w,3),'M2','HISTORIC',serialize=False)
    def warm(self):
        import torch
        self.status['gpu_warm_start']=clock()
        with torch.inference_mode():
            for w,h in self.shape_for:self.vis.infer(self.args,np.zeros((h,w,3),np.uint8),'M2','HISTORIC',serialize=False)
        self.status['gpu_ready']=clock()
    def process_loop(self):
        import torch
        with torch.inference_mode():
            while True:
                v=self.batch.get()
                if v is None:break
                r,_=v
                try:
                    r['infer_start']=clock()
                    _,(mask,unused,stages)=self.process(v)
                    r.update(stages);r.update(infer_done=clock(),serialize_queue_depth=self.serial.qsize())
                    if self.stage in ('R0','R1'):self.serialize((r,mask))
                    else:
                        try:self.serial.put_nowait((r,mask))
                        except Full:r['evidence_status']='SERIAL_QUEUE_DROP'
                except Exception as ex:r.update(evidence_status='INFERENCE_ERROR',error=repr(ex));self.error.append(repr(ex))
    def encode_mask(self,mask):
        if self.stage=='R4':
            plain=np.packbits(mask,axis=None).tobytes()
            return zlib.compress(plain,1),sha(plain),'packed'
        b=BytesIO();Image.fromarray(mask.astype(np.uint8)*255).save(b,format='PNG',compress_level=3)
        return b.getvalue(),None,'png'
    def serialize(self,job):
        r,mask=job;r['serialize_start']=clock()
        blob,pixel_hash,kind=self.encode_mask(mask)
        r.update(serialize_done=clock(),mask_sha256=sha(blob),mask_bytes=len(blob),mask_encoding=kind,
                 model_sha256=self.args[2],geometry_check=list(mask.shape)==[r['height'],r['width']])
        if kind=='packed':
            unpack=zlib.decompress(blob)
            assert len(unpack)==(r['width']*r['height']+7)//8 and sha(unpack)==pixel_hash
        else:
            with Image.open(BytesIO(blob)) as im:assert im.size==(r['width'],r['height'])
        assert r['geometry_check'];r['association']='VALID_ID_GEOMETRY_LOCAL'
        identity=(r['source'],r['frame'],r['receiver_rgb_sha256'],r['model_sha256'])
        if self.stage in ('R3','R4'):
            with self.lock:
                self.memory[identity]=(r['mask_sha256'],blob)
                if len(self.memory)>32:self.memory.popitem(last=False)
                retained_hash,retrieved=self.memory[identity]
                assert sha(retrieved)==retained_hash
                r['evidence_ready']=clock();r['evidence_status']='MEMORY_READY'
            r['writer_queue_depth']=self.disk.qsize()
            try:self.disk.put_nowait((r,blob))
            except Full:r['evidence_status']='MEMORY_READY_DURABLE_QUEUE_DROP'
        else:self.commit((r,blob))
        if self.preview and r.get('evidence_ready'):self.preview.evidence(r,mask)
    def commit(self,job):
        r,blob=job
        name=f"{r['source']}_{r['index']:04d}.{r['mask_encoding']}"
        r['write_start']=clock();path=self.out/name
        with path.with_suffix(path.suffix+'.tmp').open('wb') as f:
            f.write(blob);f.flush();os.fsync(f.fileno())
        path.with_suffix(path.suffix+'.tmp').replace(path)
        r['file_fsync_publish_done']=clock()
        assert sha(path)==r['mask_sha256']
        r.update(durable_commit=clock(),mask_path=path.relative_to(R).as_posix(),evidence_status='COMMITTED')
        if 'evidence_ready' not in r:r['evidence_ready']=r['durable_commit']
        if self.preview:self.preview.commit(r)
    def drain(self,q,fn):
        while True:
            x=q.get()
            if x is None:break
            try:fn(x)
            except Exception as ex:
                x[0].update(evidence_status='COMMIT_OR_SERIAL_ERROR',error=repr(ex));self.error.append(repr(ex))
    def start(self):
        self.warm()
        self.threads=[Thread(target=self.process_loop),
                      Thread(target=self.drain,args=(self.serial,self.serialize)),
                      Thread(target=self.drain,args=(self.disk,self.commit))]
        for t in self.threads:t.start()
    def close(self):
        for q,t in zip((self.batch,self.serial,self.disk),self.threads):
            q.put(None,timeout=20);t.join(35)
            if t.is_alive():self.error.append('evidence thread timeout')
        dump(self.out/'GPU_STARTUP.json',self.status)
