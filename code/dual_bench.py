"""Paired two-source actual TCP H.264 and evidence trials."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
import argparse,cv2,subprocess,sys
from common import *
from sender import Sender
from receiver import Receiver
from telemetry import Monitor
from gpu_worker import Worker
from evidence_lane import Lane
CONFIG=j(R/'protocol/EXPERIMENT_LOCK.json')
class Load:
    def __init__(self,out,kind):self.out=out;self.kind=kind;self.p=[];self.stop=out/'LOAD_STOP'
    def open(self):
        if self.kind not in ('CPU','GPU'):return
        if self.stop.exists():self.stop.unlink()
        markers=[]
        for i in range(6 if self.kind=='CPU' else 1):
            x=self.out/f'LOAD_READY_{i}'
            if x.exists():x.unlink()
            markers.append(x)
            self.p.append(subprocess.Popen([sys.executable,'-B',str(R/'code/loadgen.py'),self.kind,str(x),str(self.stop)],
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=FLAGS))
        end=clock()+35
        while not all(m.exists() for m in markers):
            if clock()>end or any(p.poll() is not None for p in self.p):
                self.close();raise RuntimeError('load generator startup failure')
            sleep(.05)
    def close(self):
        if self.p:self.stop.write_text('stop')
        for p in self.p:
            try:p.wait(timeout=8)
            except subprocess.TimeoutExpired:p.terminate();p.wait(7)
def dims(source,obs):
    a=cv2.VideoCapture(str(B/CONFIG['sources'][source]['path']))
    w,h,n=int(a.get(cv2.CAP_PROP_FRAME_WIDTH)),int(a.get(cv2.CAP_PROP_FRAME_HEIGHT)),int(a.get(cv2.CAP_PROP_FRAME_COUNT))
    a.release();assert w and h
    if obs and obs<h:return round(w*obs/h),obs,n
    return w,h,n
def run(case,worker,preview=None):
    p=R/'runs'/case['name'];p.mkdir(exist_ok=True)
    if (p/'STATUS.json').exists():return j(p/'STATUS.json')
    config=CONFIG['architectures'][case['arm']]
    shape={k:dims(k,config['observation']) for k in case['keys']}
    for k,(_,_,n) in shape.items():
        assert case['group']=='SOAK' or CONFIG['sources'][k]['first_frame']+case['n']<n,(k,n)
    started=clock();new=None;standby=None
    if case['mode'] in ('FAULT','COLD'):
        new=Worker();new.ready();worker=new
    if case['mode']=='FAULT':
        standby=Worker();standby.ready()
    lane=Lane(p,case,config,worker,preview)
    video={};send={}
    monitor=Monitor(p);load=Load(p,case['mode'])
    timer=None;worker_clock=clock()
    try:
        load.open();lane.start()
        for k in case['keys']:
            w,h,n=shape[k]
            d=p/k;rec=Receiver(d,k,'R4',lane.video,'SW',True);rec.start(w,h);video[k]=rec
            send[k]=Sender(d,k,'T2','ORIGINAL',rec.submit,optimize=True,raw_callback=lane.raw,
                           slots=case['n'],obs_height=config['observation'],allow_soak_loop=case['group']=='SOAK')
        with ThreadPoolExecutor(len(send)) as pool:
            list(pool.map(lambda x:x.prepare(),send.values()))
            for k,a in video.items():assert a.ready.wait(15) and not a.error,(k,a.error)
            barrier=clock();t0=barrier+.22
            if preview:preview.begin_capture(t0,barrier,started,case)
            if standby:
                def inject():
                    pause(t0+4)
                    lane.switch(standby)
                timer=Thread(target=inject,name='controlled_worker_process_stop');timer.start()
            monitor.start()
            list(pool.map(lambda x:x.capture(t0),send.values()))
            list(pool.map(lambda x:x.finish(t0),send.values()))
            list(pool.map(lambda x:x.finish(),video.values()))
        lane.close()
        if timer:timer.join(20)
        monitor.close()
        frames_out=[x for s in send.values() for x in s.frames]
        for r in frames_out:
            r['requested']=int(r['index']) in lane.want
            if r['requested']:r.setdefault('evidence_status','UNAVAILABLE_BEFORE_ADMISSION')
            r.update(run=case['name'],architecture=case['arm'],hz=case['hz'],group=case['group'])
        tab(p/'TIMELINE.csv',frames_out)
        for r in frames_out:
            if r.get('association')=='VALID_LOCAL':
                assert r.get('evidence_ready') and r.get('model_sha256')==worker.startup['version']
        result=case|dict(t0=t0,started=started,barrier=barrier,capture_slots=len(frames_out),barrier_elapsed=barrier-started,
                    worker_pid=worker.proc.pid,worker_startup=worker.startup,standby_startup=standby.startup if standby else None,
                    video_decoded=sum(bool(x.get('decoder_ready')) for x in frames_out),
                    valid=sum(bool(x.get('evidence_ready')) for x in frames_out),
                    durable=sum(bool(x.get('durable_commit')) for x in frames_out),
                    errors=lane.errors+sum((s.error for s in send.values()),[])+sum((s.error for s in video.values()),[]),
                    evidence_status=dict(Counter(x['evidence_status'] for x in frames_out if x.get('evidence_status'))))
        dump(p/'EVENTS.json',lane.events)
        dump(p/'STATUS.json',result)
        print(case['name'],result['video_decoded'],result['valid'],result['durable'],result['errors'],flush=True)
        return result
    finally:
        load.close()
        if standby:standby.shutdown()
        if new and not lane.fault:new.shutdown()
def main():
    p=argparse.ArgumentParser();p.add_argument('--dry',action='store_true');p.add_argument('--primary',action='store_true')
    a=p.parse_args()
    cv2.setNumThreads(1)
    cold=clock();w=Worker();ready=w.ready()
    dump(R/'audit'/('DRY_WORKER_STARTUP.json' if a.dry else 'WORKER_STARTUP.json'),dict(ready,initiated=cold,worker_spawn_qpc=w.started))
    plan=CONFIG['schedule']
    if a.dry:plan=[x|dict(name='DRY_'+x['arm']) for x in plan[:6]]
    if a.primary:plan=[x for x in plan if x['group']=='PRIMARY']
    path=R/'results'/('DRY_INDEX.json' if a.dry else 'RUN_INDEX.json')
    result={x['name']:x for x in j(path)} if path.exists() else {}
    try:
        for x in plan:
            if x['name'] in result:continue
            z=run(x,w);result[x['name']]=z
            dump(path,list(result.values()))
    finally:w.shutdown()
if __name__=='__main__':main()
