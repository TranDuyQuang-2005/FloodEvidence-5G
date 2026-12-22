"""Paced source and instrumented FFmpeg image2/FLV encoders."""
from threading import Thread,Event
from queue import Queue,Full
from datetime import datetime
import re,subprocess
from io import BufferedReader
import cv2,numpy as np
from common import *
from flv import tags,config,nalunits,annex,nals
LOCK=j(R/'protocol/LOCAL_LOCK.json')
N=int(LOCK['seconds']*25)
class Sender:
    def __init__(self,out,name,mode,profile,deliver=None,optimize=False,raw_callback=None,slots=N,obs_height=0,allow_soak_loop=False, flags=None):
        self.out=out;self.name=name;self.mode=mode;self.profile=profile;self.deliver=deliver
        self.source=LOCK['sources'][name];self.frames=[];self.units={};self.stats={};self.startup={};self.error=[]
        self.ready=Event();self.done=Event();self.jobs=Queue(maxsize=2);self.output_order=Queue()
        self.warm=0 if mode=='T0' else LOCK['warm_frames']
        self.arrival=0;self.avcc=b'';self.prefix=[];self.trace=[]
        self.proc=None;self.cap=None;self.optimize=optimize;self.raw_callback=raw_callback;self.predecode=None
        self.slots=slots;self.obs_height=obs_height;self.allow_soak_loop=allow_soak_loop
        self.flags=flags or {}
        if self.flags.get('paced'):self.jobs=Queue(6)
    def prepare(self):
        self.startup['source_open_start']=clock()
        cap=cv2.VideoCapture(str(B/self.source['path']));self.cap=cap
        self.startup['source_open_end']=clock();assert cap.isOpened()
        self.w,self.h=[int(cap.get(x)) for x in (cv2.CAP_PROP_FRAME_WIDTH,cv2.CAP_PROP_FRAME_HEIGHT)]
        self.src_w,self.src_h=self.w,self.h
        if self.obs_height and self.src_h>self.obs_height:
            self.w,self.h=round(self.src_w*self.obs_height/self.src_h),self.obs_height
        self.clip_frame_count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        assert cap.get(cv2.CAP_PROP_FPS)==25 and (self.allow_soak_loop or self.clip_frame_count>self.source['first_frame']+self.slots)
        self.startup['seek_start']=clock();cap.set(cv2.CAP_PROP_POS_FRAMES,self.source['first_frame']);self.startup['seek_end']=clock()
        if self.warm:
            self.startup['first_source_decode_start']=clock();ok,img=cap.read();self.startup['first_source_decode_end']=clock();assert ok
            if self.optimize:self.predecode=(img,cap.get(cv2.CAP_PROP_POS_MSEC)/1000)
            else:
                self.startup['reset_seek_start']=clock();cap.set(cv2.CAP_PROP_POS_FRAMES,self.source['first_frame']);self.startup['reset_seek_end']=clock()
        self.out.mkdir(parents=True,exist_ok=True)
        c=LOCK['profiles'][self.profile];self.disk=self.mode in ('T0','T1');self.gop=c['gop']
        args=['ffmpeg','-y','-nostdin','-hide_banner','-loglevel','info','-debug_ts',
              '-f','rawvideo','-pixel_format','rgb24','-video_size',f'{self.w}x{self.h}','-framerate','25','-i','pipe:0','-an']
        if self.mode=='T4':
            args+=['-c:v','h264_mf','-hw_encoding','1','-scenario','live_streaming','-rate_control','cbr','-b:v','8M' if self.h==1080 else '5M','-pix_fmt','nv12','-bf','0','-g',str(self.gop)]
        else:
            args+=['-c:v','libx264','-preset',c['preset'],'-crf',str(c['crf']),'-threads','2','-tune','zerolatency',
                '-pix_fmt',c['pix'],'-g',str(self.gop),'-keyint_min',str(self.gop),'-sc_threshold','0','-bf','0',
                '-x264-params','aud=1:repeat-headers=1']
        if self.warm:
            args+=['-force_key_frames',','.join(f'{i/25:.2f}' for i in range(self.warm,self.slots+self.warm,self.gop))]
        if self.disk:
            self.au_dir=self.out/'au';self.au_dir.mkdir(exist_ok=True)
            args+=['-f','image2','-atomic_writing','1','-start_number','0',str(self.au_dir/'%05d.h264')]
        else:args+=['-flush_packets','1','-flvflags','no_duration_filesize','-f','flv','pipe:1']
        self.startup['encoder_process_launch_start']=clock()
        if self.optimize:
            from process_pipe import popen
            self.proc=popen(args,massive_out=not self.disk,stderr=subprocess.PIPE)
        else:
            self.proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE if not self.disk else subprocess.DEVNULL,
                stderr=subprocess.PIPE,bufsize=0,creationflags=FLAGS)
        self.startup['encoder_process_launch_end']=clock()
        dump(self.out/'ENCODER_ARGS.json',args)
        self.reader=Thread(target=self.guarded,args=(self.publish,));self.reader.start()
        self.logger=Thread(target=self.guarded,args=(self.log,));self.logger.start()
        self.writer=Thread(target=self.guarded,args=(self.write,));self.writer.start()
        if self.warm:
            self.startup['warm_encoder_start']=clock()
            dummy=bytes(self.w*self.h*3)
            for i in range(self.warm):
                self.jobs.put((dict(index=-self.warm+i,source=self.name,warm=True,width=self.w,height=self.h),dummy),timeout=15)
            if not self.ready.wait(25):raise RuntimeError(f'encoder warm-up timeout {self.name} {self.error}')
        self.startup['encoder_ready']=clock()
    def guarded(self,fn):
        try:fn()
        except BaseException as e:self.error.append(f'{fn.__name__}: {type(e).__name__}: {e}');self.done.set()
    def log(self):
        with (self.out/'ENCODER_STDERR.log').open('wb') as log:
            stream=BufferedReader(self.proc.stderr) if self.optimize else self.proc.stderr
            for l in iter(stream.readline,b''):
                at=clock();log.write(l)
                x=l.decode('utf8','replace')
                k=re.search(r'encoder <- .*frame_pts:(\d+)',x)
                if k:self.stats.setdefault(int(k[1]),{}).update(ff_encoder_input_observed=at)
                k=re.search(r'encoder -> .*pkt_pts:(\d+) .*pkt_dts:(-?\d+)',x)
                if k:self.stats.setdefault(int(k[1]),{}).update(ff_encoder_output_observed=at,ff_pkt_pts=int(k[1]),ff_pkt_dts=int(k[2]))
                k=re.search(r'muxer <- .*pts_time:([\d.]+).*?encode ([\d.]+)ms',x)
                if k:self.stats.setdefault(round(float(k[1])*25),{}).update(ff_internal_encode_ms=float(k[2]))
    def write(self):
        seq=0
        with self.proc.stdin:
            while True:
                v=self.jobs.get()
                if v is None:break
                r,data=v;r['coded_index']=seq;r['encoder_submit']=clock();seq+=1
                self.output_order.put(r)
                left=memoryview(data)
                while left:
                    n=self.proc.stdin.write(left)
                    if not n:raise RuntimeError('encoder pipe closed')
                    left=left[n:]
                r['encoder_input_end']=clock()
        self.output_order.put(None)
    def publish(self):
        if self.disk:
            while True:
                r=self.output_order.get()
                if r is None:break
                i=r['coded_index'];p=self.au_dir/f'{i:05d}.h264';start=clock();attempts=0
                while True:
                    observed=clock();attempts+=1
                    try:src=p.read_bytes();complete=clock();break
                    except (FileNotFoundError,PermissionError):
                        if clock()-start>20 or self.proc.poll() not in (None,0):raise RuntimeError(f'missing AU {i}')
                        sleep(.001)
                r.update(observer_poll_start=start,observer_attempts=attempts,publication_observed=observed,au_ready=complete)
                self.accept(r,src,src,i*40,i*40)
        else:
            stream=BufferedReader(self.proc.stdout,65536) if self.optimize else self.proc.stdout
            with (self.out/'ENCODED.flv').open('wb') as archive:
                s=None
                for kind,pts,dts,tag,data in tags(stream):
                    present=clock()
                    if kind in ('HEADER','OTHER','AVCC'):self.prefix.append(tag)
                    if kind=='AVCC':s=config(data);self.avcc=data
                    if kind=='AU':
                        r=self.output_order.get(timeout=15);assert r is not None and s
                        size,params=s
                        r.update(publication_observed=present,au_ready=present,observer_attempts=0)
                        self.accept(r,tag,annex(nalunits(data,size),params),pts,dts)
                    archive.write(tag)
    def accept(self,r,wire,raw,pts,dts):
        i=r['coded_index'];assert pts==dts and pts==40*i,(i,pts,dts)
        types=nals(raw);assert any(i in types for i in (1,5))
        if 5 in types:assert {7,8}<=set(types)
        r.update(codec_pts_ms=pts,codec_dts_ms=dts,idr=5 in types,nals=' '.join(map(str,types)),
            bytes_h264=len(raw),bytes_wire=len(wire),au_sha256=sha(raw),wire_sha256=sha(wire),send_kind='FLV' if not self.disk else 'ANNEX_B',capture_status='ENCODED')
        if i==0:self.startup['encoder_first_au_observed']=r['au_ready']
        if self.deliver:self.deliver(r,wire,raw,self.prefix)
        self.units[i]=(r,wire,raw)
        if r['warm'] and i==0:self.ready.set()
    def source_read(self,cap,i,usable):
        epoch=i//usable
        seek=None
        if i and i%usable==0:
            assert self.allow_soak_loop
            a=clock();cap.set(cv2.CAP_PROP_POS_FRAMES,self.source['first_frame']);seek=(clock()-a)*1000
        if i==0 and self.predecode is not None:
            img,pts=self.predecode
            return (True,img),self.startup['first_source_decode_end'],pts,True,epoch,seek
        q=cap.read()
        return q,clock(),cap.get(cv2.CAP_PROP_POS_MSEC)/1000,False,epoch,seek
    def capture(self,t0):
        cap=self.cap;last=float('-inf')
        usable=self.clip_frame_count-self.source['first_frame']
        ahead=Queue(3) if self.flags.get('paced') else None
        if ahead is not None:
            def produce():
                for slot in range(self.slots):ahead.put(self.source_read(cap,slot,usable),timeout=15)
            producer=Thread(target=self.guarded,args=(produce,),name='bounded-input-read-ahead');producer.start()
        for i in range(self.slots):
            scheduled=t0+i/25
            # Do not shorten subsequent capture intervals to chase the schedule.
            if self.mode=='T0':sleep(max(0.,scheduled-clock()))
            else:pause(scheduled if ahead is not None else max(scheduled,last+.038))
            at=clock();last=at
            if ahead is None:q,decoded,pts,prefetched,epoch,loop_seek_ms=self.source_read(cap,i,usable)
            else:
                q,decoded,pts,prefetched,epoch,loop_seek_ms=ahead.get(timeout=12)
            f=self.source['first_frame']+(i%usable)
            chunk=self.source['chunk']+(f'#loop{epoch}' if epoch else '')
            r=dict(source=self.name,chunk=chunk,publisher_chunk=self.source['chunk'],loop_epoch=epoch,loop_seek_ms=loop_seek_ms,frame=f,index=i,
                   media_pts_s=pts,expected_pts_s=f/25,scheduled=scheduled,actual_capture=at,source_prefetched=prefetched,
                   source_decode_ready=decoded,warm=False,width=self.w,height=self.h,native_w=self.src_w,native_h=self.src_h,
                   queue_depth_capture=self.jobs.qsize(),capture_status='CAPTURED')
            self.frames.append(r)
            if not q[0]:r['capture_status']='SOURCE_MISSING';continue
            if self.mode!='T0' and ahead is None and at-scheduled>LOCK['max_capture_lateness_ms']/1000:
                r['capture_status']='RAW_STALE_DROP';continue
            r['source_copy_start']=clock();bgr=q[1];rgb=cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB);r['source_copy_end']=clock()
            assert abs(r['media_pts_s']-r['expected_pts_s'])<.002
            if self.raw_callback:self.raw_callback(r,rgb)
            if (self.w,self.h)!=(self.src_w,self.src_h):
                stamp=clock();rgb=cv2.resize(rgb,(self.w,self.h),interpolation=cv2.INTER_AREA);r['observation_resize_ms']=(clock()-stamp)*1000
            rgb=memoryview(rgb).cast('B') if self.flags.get('memory') or ahead is not None else rgb.tobytes()
            try:
                if self.mode=='T0' or ahead is not None:self.jobs.put((r,rgb),timeout=12)
                else:self.jobs.put_nowait((r,rgb))
            except Full:r['capture_status']='RAW_QUEUE_DROP'
        if ahead is not None:producer.join(12);assert not producer.is_alive()
        cap.release()
        self.jobs.put(None,timeout=12)
    def finish(self,t0):
        self.writer.join(30)
        rc=self.proc.wait(timeout=30);self.reader.join(25);self.logger.join(10)
        if self.reader.is_alive() or self.writer.is_alive():self.error.append('thread timeout')
        if rc:self.error.append(f'encoder exit {rc}')
        for x in self.frames:
            if x.get('coded_index') is not None:x.update(self.stats.get(x['coded_index'],{}))
        tab(self.out/'CAPTURE_TIMELINE.csv',self.frames)
        dump(self.out/'STARTUP.json',dict(self.startup,t0=t0,errors=self.error))
        if not self.disk:
            assert (self.out/'ENCODED.flv').stat().st_size>0
        return self.frames
