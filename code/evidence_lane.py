"""Timed evidence messages, per-source admission and atomic durable bundles."""
import hashlib,socket,struct,zlib
from collections import OrderedDict,deque
from threading import Thread,Condition,Lock
from queue import Queue,Full,Empty
from io import BytesIO
import numpy as np,cv2
from PIL import Image
from common import *
from persistence_worker import Persistence
WIRE=struct.Struct('!I32s')
COUNT=struct.Struct('!I')
def enqueue(queue,item,r,reason):
    try:queue.put_nowait(item);return True
    except Full:r['evidence_status']=reason;return False
def geometry(r):return int(r['evidence_w']),int(r['evidence_h'])
def identity(r):return (r['source'],r['chunk'],int(r['frame']),float(r['media_pts_s']))
def jpeg(pixels,quality):
    b=BytesIO();Image.fromarray(pixels).save(b,format='JPEG',quality=quality);return b.getvalue()
def record(meta,jpg=b'',mask=b'',detail=b''):
    meta=meta|dict(jpg_len=len(jpg),mask_len=len(mask),detail_len=len(detail),jpg_sha256=sha(jpg),mask_sha256=sha(mask),detail_sha256=sha(detail))
    head=json.dumps(meta,separators=(',',':'),ensure_ascii=True).encode()
    return COUNT.pack(len(head))+head+jpg+mask+detail
def unpack(b):
    hs=COUNT.unpack(b[:4])[0]
    assert 0<hs<=len(b)-4
    m=json.loads(b[4:4+hs]);i=4+hs;a=[]
    for k in ('jpg','mask','detail'):
        size=m[k+'_len'];piece=b[i:i+size]
        assert size==len(piece) and sha(piece)==m[k+'_sha256']
        i+=size;a.append(piece)
    assert i==len(b)
    return m,*a
def durable(path,body):
    tmp=path.with_suffix('.part')
    with tmp.open('wb') as f:
        f.write(body);f.flush();os.fsync(f.fileno())
    tmp.replace(path)
class Fair:
    def __init__(self,sources,ab,paired=False):
        self.queues={k:deque() for k in sources};self.keys=list(sources);self.pos=0
        self.paired=paired;self.cv=Condition();self.fifo=ab=='fifo';self.cap=1 if ab=='queue1' else 2;self.ended=False
    def put(self,row,job):
        k=row['source']
        with self.cv:
            row['infer_queue_depth']=sum(map(len,self.queues.values()));row['source_queue_depth']=len(self.queues[k])
            if len(self.queues[k])>=self.cap:
                row['evidence_status']='INFERENCE_DROP_SOURCE_CAP';return False
            row['infer_admitted']=clock();self.queues[k].append(job);self.cv.notify();return True
    def get(self):
        with self.cv:
            self.cv.wait_for(lambda:self.ended or any(self.queues.values()))
            live=[k for k in self.keys if self.queues[k]]
            if not live:return None
            if self.paired and len(live)==1 and not self.ended:
                start=clock()
                self.cv.wait_for(lambda:self.ended or all(self.queues.values()),timeout=.003)
                live=[k for k in self.keys if self.queues[k]]
                self.queues[live[0]][0][0]['co_admission_wait_ms']=(clock()-start)*1000
            if self.paired and len(live)==2 and (self.queues[live[0]][0][0]['index']==self.queues[live[1]][0][0]['index']):
                # Give the long-path source the first dispatch when both release the same slot.
                k=live[1];self.pos=0
            elif self.fifo:k=min(live,key=lambda k:self.queues[k][0][0]['infer_admitted'])
            else:
                while self.keys[self.pos] not in live:self.pos=(self.pos+1)%len(self.keys)
                k=self.keys[self.pos];self.pos=(self.pos+1)%len(self.keys)
            return self.queues[k].popleft()
    def close(self):
        with self.cv:self.ended=True;self.cv.notify_all()

class Lane:
    def __init__(self,out,run,arch,worker,preview=None):
        self.out=out;self.run=run;self.arm=arch;self.worker=worker;self.preview=preview
        self.ab=run['opts'].get('ablation');self.flags=run.get('flags',{});self.want=set() if self.flags.get('no_ai') else set(frames(run['n'],run['hz']))
        self.started_ok=False
        self.generation=0;self.fault=False;self.errors=[];self.events=[]
        self.pending={};self.complete={};self.images=OrderedDict();self.wait_masks={};self.bytes_cache=OrderedDict()
        self.cv=Lock()
        self.admit=Fair(run['keys'],self.ab,self.flags.get('fair_pair'));self.raw_jobs=Queue(4);self.transfer=Queue(12);self.persist=Queue(24);self.serial=Queue(4)
        self.jobs=[];self.io_jobs=[]
        self.media_key=arch['where']
        self.network=self.media_key!='video' and not self.flags.get('no_ai')
        (out/'evidence').mkdir(exist_ok=True)
        self.occupancy_max=CounterLite()
        self.join_q=Queue(24) if self.flags.get('isolated_join') else None
        self.join_t=None
        self.process_disk=Persistence(out/'evidence',run['mode'],self.events,self.committed,self.errors) if self.flags.get('process_disk') else None
    def committed(self,r):
        if self.preview:self.preview.commit(r)
    def fail(self,r,status):
        r['evidence_status']=status
    def guarded(self,fn):
        try:fn()
        except BaseException as ex:self.errors.append(f'{fn.__name__}: {type(ex).__name__}: {ex}')
    def launch(self,fn):
        t=Thread(target=self.guarded,args=(fn,),name=fn.__name__);t.start();return t
    def start(self):
        if self.network:
            l=socket.socket();l.bind(('127.0.0.1',0));l.listen(1)
            self.client=socket.create_connection(l.getsockname(),timeout=8);self.server,_=l.accept();l.close()
            self.client.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            self.client.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,2*1024**2)
            self.server.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,2*1024**2)
            self.io_jobs=[self.launch(self.send),self.launch(self.receive)]
        if self.flags.get('no_ai'):
            self.started_ok=True;return
        if self.join_q is not None:self.join_t=self.launch(self.handle_video_join)
        self.raw_t=self.launch(self.prepare_snapshots)
        self.gpu_t=self.launch(self.compute)
        self.ser_t=self.launch(self.serialize)
        if self.process_disk:self.process_disk.start();self.disk_t=None
        else:self.disk_t=self.launch(self.write)
        self.started_ok=True
    def abort_start(self):
        for name in ('client','server'):
            x=getattr(self,name,None)
            if x:
                try:x.shutdown(socket.SHUT_RDWR);x.close()
                except OSError:pass
        self.admit.close()
        for q in (self.raw_jobs,self.serial,self.persist,self.join_q):
            if q:
                try:q.put_nowait(None)
                except Full:pass
    def raw(self,r,rgb):
        r['requested']=r['index'] in self.want
        if not r['requested'] or self.media_key=='video':return
        if self.preview and self.preview.paused():self.fail(r,'DEMO_AI_PAUSE');return
        if self.media_key=='receiver_jpeg':
            enqueue(self.raw_jobs,(r,rgb),r,'SNAPSHOT_QUEUE_DROP')
        else:
            self.admit.put(r,(r,rgb,self.generation,b''))
    def video(self,r,data):
        if self.preview:self.preview.video(r,data)
        r['requested']=r['index'] in self.want
        if not r['requested']:return
        if self.media_key=='video':
            if self.preview and self.preview.paused():self.fail(r,'DEMO_AI_PAUSE');return
            r.update(evidence_w=r['width'],evidence_h=r['height'],evidence_rgb_origin='video_decode')
            rgb=np.frombuffer(data,np.uint8).reshape(r['height'],r['width'],3)
            self.admit.put(r,(r,rgb,self.generation,b''))
        elif self.media_key=='sender_join':
            if self.join_q is None:self.video_handshake(r)
            else:
                r['join_queue_depth']=self.join_q.qsize()
                enqueue(self.join_q,r,r,'JOIN_DISPATCH_QUEUE_CAP')
    def video_handshake(self,r):
        with self.cv:
            self.images[identity(r)]=r['receiver_rgb_sha256']
            r['join_video_signal']=clock()
            if len(self.images)>24:self.images.popitem(last=False)
            waiting=self.wait_masks.pop(identity(r),None)
        if waiting:self.finalize(*waiting)
    def handle_video_join(self):
        while True:
            r=self.join_q.get()
            if r is None:return
            self.video_handshake(r)
    def prepare_snapshots(self):
        while True:
            x=self.raw_jobs.get()
            if x is None:return
            r,rgb=x;b=clock();r['native_rgb_sha256']=sha(memoryview(rgb).cast('B'))
            jpg=jpeg(rgb,65);r['jpeg_encode_ms']=(clock()-b)*1000
            r.update(evidence_w=rgb.shape[1],evidence_h=rgb.shape[0],evidence_rgb_origin='receiver_jpeg')
            q=b''
            if r['index']==77:
                d=clock();q=jpeg(rgb,90);r['detail_encode_ms']=(clock()-d)*1000
            m=self.record_info(r,generation=self.generation,kind='SNAPSHOT')
            enqueue(self.transfer,(r,record(m,jpg=jpg,detail=q)),r,'SNAPSHOT_TRANSPORT_QUEUE_DROP')
    def record_info(self,r,generation,kind='EVIDENCE',model=None):
        return dict(identity=identity(r),capture_s=r['scheduled'],generation=generation,kind=kind,
                    model=model,evidence_w=r['evidence_w'],evidence_h=r['evidence_h'],mask_encoding=r.get('mask_encoding'))
    def compute(self):
        while True:
            job=self.admit.get()
            if job is None:return
            r,rgb,gen,jpg=job
            if gen!=self.generation:self.fail(r,'GENERATION_DROP');continue
            worker=self.worker;r['infer_start']=clock()
            r.update(evidence_w=rgb.shape[1],evidence_h=rgb.shape[0],worker_generation=gen)
            if self.media_key.startswith('sender_'):
                r['evidence_rgb_origin']=self.media_key
            try:bits,version=worker.infer(r,rgb,self.arm['ai'],self.ab,optimized=self.flags.get('memory',False))
            except Exception as e:
                if self.fault and gen!=self.generation:
                    self.fail(r,'WORKER_RESTART_IN_FLIGHT');continue
                self.fail(r,'WORKER_ERROR');self.errors.append(repr(e));continue
            r['infer_return']=clock();r['model_sha256']=version
            if gen!=self.generation:self.fail(r,'GENERATION_DROP');continue
            enqueue(self.serial,(r,rgb,gen,jpg,bits),r,'SERIALIZER_QUEUE_DROP')
    def serialize(self):
        while True:
            v=self.serial.get()
            if v is None:return
            r,rgb,gen,jpg,bits=v
            w,h=geometry(r);s=clock()
            if self.ab=='png':
                a=np.unpackbits(np.frombuffer(bits,np.uint8))[:w*h].reshape(h,w)*255
                b=BytesIO();Image.fromarray(a).save(b,format='PNG',compress_level=3);mb=b.getvalue();codec='png'
            else:mb=zlib.compress(bits,1);codec='packbits_zlib'
            r['mask_encoding']=codec;r['mask_bytes']=len(mb);r['mask_sha256']=sha(mb)
            r['mask_serialize_ms']=(clock()-s)*1000
            if self.media_key=='sender_jpeg':
                s=clock();jpg=jpeg(rgb,65);r['jpeg_encode_ms']=(clock()-s)*1000
            meta=self.record_info(r,generation=gen,model=r['model_sha256'])
            meta['input_rgb_sha256']=r['inference_input_sha256']
            b=record(meta,jpg,mb)
            if self.media_key.startswith('sender_'):
                enqueue(self.transfer,(r,b),r,'EVIDENCE_TX_QUEUE_DROP')
            else:self.finalize(r,b)
    def send(self):
        k=0
        with self.client:
            while True:
                msg=self.transfer.get()
                if msg is None:return
                r,body=msg
                ident=COUNT.pack(k)+body
                jmeta=json.loads(body[4:4+COUNT.unpack(body[:4])[0]])
                with self.cv:self.pending[k]=r
                r['evidence_tx_start']=clock();r['evidence_wire_bytes']=len(ident)+WIRE.size;r['detail_wire_bytes']=jmeta['detail_len']
                self.client.sendall(WIRE.pack(len(ident),bytes.fromhex(sha(ident)))+ident)
                r['evidence_tx_end']=clock();k+=1
    def receive(self):
        with self.server,self.server.makefile('rb',buffering=65536) as io:
            while True:
                p=exact(io,WIRE.size)
                if not p:return
                n,d=WIRE.unpack(p);v=exact(io,n);at=clock()
                assert len(v)==n and sha(v)==d.hex()
                k=COUNT.unpack(v[:4])[0];body=v[4:]
                with self.cv:r=self.pending.pop(k)
                meta,jpg,mb,detail=unpack(body)
                r['evidence_rx']=at;r['side_integrity']=True
                if not self.check_identity(r,meta):continue
                if meta['kind']=='SNAPSHOT':
                    t=clock()
                    with Image.open(BytesIO(jpg)) as f:rgb=np.array(f.convert('RGB'))
                    r['jpeg_decode_ms']=(clock()-t)*1000;r['evidence_jpeg_sha256']=sha(jpg)
                    if detail:
                        start=clock()
                        dst=self.out/'evidence'/f"{r['source']}_{int(r['index']):04d}_detail.jpg"
                        # The locked index 77 requests detail; use a separate persisted asset.
                        dst.write_bytes(detail);assert sha(dst)==meta['detail_sha256']
                        r.update(detail_path=dst.relative_to(R).as_posix(),detail_sha256=meta['detail_sha256'],
                                 detail_materialize_ms=(clock()-start)*1000)
                    self.admit.put(r,(r,rgb,self.generation,jpg))
                elif self.media_key=='sender_join':
                    with self.cv:
                        rgbhash=self.images.get(identity(r))
                        if rgbhash is None:
                            if len(self.wait_masks)>=24:
                                old=next(iter(self.wait_masks));self.fail(self.wait_masks.pop(old)[0],'VIDEO_JOIN_QUEUE_CAP')
                            self.wait_masks[identity(r)]=(r,body,(meta,jpg,mb,detail) if self.flags.get('serialize') else None)
                    if rgbhash is not None:self.finalize(r,body,(meta,jpg,mb,detail) if self.flags.get('serialize') else None)
                else:self.finalize(r,body)
    def check_identity(self,r,m):
        if tuple(m['identity'])!=identity(r) or m['capture_s']!=r['scheduled']:
            r['association']='REJECTED_ID_OR_PTS';self.fail(r,'REJECTED_ID_OR_PTS');return False
        if m['generation']!=self.generation:
            self.fail(r,'GENERATION_DROP');return False
        return True
    def finalize(self,r,body,parsed=None):
        start=clock();m,jpg,mb,detail=parsed if parsed is not None else unpack(body)
        if not self.check_identity(r,m):return
        w,h=geometry(r);assert (w,h)==(m['evidence_w'],m['evidence_h'])
        assert m['model']==r.get('model_sha256') and m['input_rgb_sha256']==r.get('inference_input_sha256')
        if m['mask_encoding']=='png':
            with Image.open(BytesIO(mb)) as f:assert f.size==(w,h)
        else:assert len(zlib.decompress(mb))==(w*h+7)//8
        if self.media_key=='sender_join':
            with self.cv:rgbhash=self.images.get(identity(r))
            if not rgbhash:self.fail(r,'VIDEO_JOIN_EXPIRED');return
            assert rgbhash==r.get('receiver_rgb_sha256')
            r['joined_rgb_sha256']=rgbhash
            if self.process_disk and self.flags.get('isolated_join'):
                key=sha(json.dumps(list(identity(r)),separators=(',',':')).encode())
                body=record(m|dict(receiver_rgb_sha256=rgbhash,evidence_id=key),jpg,mb,detail)
        if jpg:r['evidence_jpeg_sha256']=sha(jpg)
        r.update(association='VALID_LOCAL',evidence_status='VERIFIED',mask_sha256=m['mask_sha256'] if parsed is not None else sha(mb),
                 evidence_hash=sha(body),assoc_verify_ms=(clock()-start)*1000)
        if self.ab=='sync_persist':
            self.commit(r,body);r['evidence_ready']=r['durable_commit']
        else:
            with self.cv:
                self.bytes_cache[identity(r)]=body
                if len(self.bytes_cache)>32:self.bytes_cache.popitem(last=False)
                if parsed is None:assert sha(self.bytes_cache[identity(r)])==r['evidence_hash']
                r['evidence_ready']=clock()
            if self.process_disk:
                self.process_disk.submit(r,body)
            else:
                r['durable_queue_depth']=self.persist.qsize()
                r['persistence_status']='PENDING'
                if not enqueue(self.persist,(r,body),r,'DURABLE_QUEUE_DROP'):r['evidence_status']='MEMORY_ONLY_DURABLE_QUEUE_DROP';r['persistence_status']='FAILED_QUEUE_CAP'
        if self.preview:self.preview.evidence(r,body)
    def commit(self,r,body):
        dst=self.out/'evidence'/f"{r['source']}_{int(r['index']):05d}.fep"
        r['writer_start']=clock()
        durable(dst,body);r['fsync_publish']=clock()
        assert sha(dst)==r['evidence_hash']
        r.update(durable_commit=clock(),evidence_status='COMMITTED',persistence_status='DURABLE',evidence_path=dst.relative_to(R).as_posix())
        self.committed(r)
    def write(self):
        while True:
            t=self.persist.get()
            if t is None:return
            self.commit(*t)
    def close(self):
        if self.flags.get('no_ai'):return
        if self.join_t:self.join_q.put(None);self.join_t.join(15);assert not self.join_t.is_alive()
        self.raw_jobs.put(None);self.raw_t.join(15)
        if self.media_key=='receiver_jpeg':
            self.transfer.put(None)
            for t in self.io_jobs:t.join(20)
        self.admit.close();self.gpu_t.join(20)
        self.serial.put(None);self.ser_t.join(20)
        if self.media_key.startswith('sender_'):
            self.transfer.put(None)
            for t in self.io_jobs:t.join(20)
        if self.process_disk:self.process_disk.close()
        else:self.persist.put(None);self.disk_t.join(25)
        assert not any(t.is_alive() for t in [self.raw_t,self.gpu_t,self.ser_t,*self.io_jobs] if t)
        if self.disk_t:assert not self.disk_t.is_alive()
        for waiting in self.wait_masks.values():self.fail(waiting[0],'VIDEO_JOIN_MISSING')
    def switch(self,standby):
        with self.cv:
            self.fault=True;self.generation+=1;old=self.worker;self.worker=standby
            self.events.append(dict(event='WORKER_PROCESS_KILL',time=clock(),generation=self.generation,old_pid=old.proc.pid,new_pid=standby.proc.pid))
        old.shutdown(kill=True)
class CounterLite(dict):
    pass

