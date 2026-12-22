"""Stabilization harness using the original A4 codec and new browser observer."""
import argparse,sys,traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
import cv2,numpy as np
from common import *
from display import Server,View
from dual_bench import Load,dims
from gpu_worker import Worker
from receiver import Receiver
from sender import Sender
from telemetry import Monitor
from evidence_lane import Lane
PLAN=j(R/'protocol/EXPERIMENT_LOCK.json')
ADDENDUM=j(R/'protocol/ISOLATION_ADDENDUM.json')
def run_local(case,w,view):
    p=R/'runs'/case['name'];p.mkdir(exist_ok=False)
    flags=case['flags'];obs=case['obs'];arch=PLAN['architecture']|{'observation':obs}
    started=clock();starts={};video={};send={};timer=None;monitor_started=False
    if case['mode'] in ('FAULT','COMBO','COLD'):
        primary=Worker();primary.ready()
    else:primary=w
    standby=Worker() if case['mode'] in ('FAULT','COMBO') else None
    if standby:standby.ready()
    case.setdefault('opts',{})
    lane=Lane(p,case,arch,primary,view)
    view.operational_lane=lane
    load=Load(p,case['mode']);monitor=Monitor(p)
    def interrupt():
        start=starts.get('t0')
        if start is None:return 0
        elapsed=clock()-start
        if 4<=elapsed<4.6:
            if not any(e['event']=='RECEIVER_FEED_INTERRUPTED' for e in lane.events):
                lane.events.append(dict(event='RECEIVER_FEED_INTERRUPTED',time=clock(),source='new1080',resume_target=start+4.6))
            return 4.6-elapsed
        return 0
    try:
        load.open();lane.start()
        for k in case['keys']:
            width,height,_=dims(k,obs)
            rec=Receiver(p/k,k,'R4',lane.video,'SW',True,observer=view.au,
                         interruption=interrupt if case['mode']=='RX' and k=='new1080' else None,paced=flags.get('paced',False))
            rec.start(width,height);video[k]=rec
            send[k]=Sender(p/k,k,'T2','ORIGINAL',rec.submit,optimize=True,raw_callback=lane.raw,
                slots=case['n'],obs_height=obs,allow_soak_loop=case['n']>=1500,flags=flags)
        with ThreadPoolExecutor(len(send)) as pool:
            list(pool.map(lambda x:x.prepare(),send.values()))
            for k,a in video.items():assert a.ready.wait(15) and not a.error,(k,a.error)
            barrier=clock();t0=barrier+.22;starts['t0']=t0
            view.begin_capture(t0,barrier,started,case)
            if standby:
                def inject():
                    pause(t0+4);lane.switch(standby)
                timer=Thread(target=inject,name='actual-ai-process-fault');timer.start()
            monitor.start();monitor_started=True
            list(pool.map(lambda x:x.capture(t0),send.values()))
            list(pool.map(lambda x:x.finish(t0),send.values()))
            list(pool.map(lambda x:x.finish(),video.values()))
        lane.close()
        if timer:timer.join(10)
        frames_out=[x for s in send.values() for x in s.frames]
        for r in frames_out:
            r['requested']=int(r['index']) in lane.want
            if r['requested']:r.setdefault('evidence_status','UNAVAILABLE_BEFORE_ADMISSION')
            if r.get('evidence_ready'):assert r['model_sha256']==primary.startup['version']
            r.update(run=case['name'],architecture=case['arm'],hz=case['hz'],group=case['group'])
        tab(p/'TIMELINE.csv',frames_out);dump(p/'EVENTS.json',lane.events)
        result=case|dict(t0=t0,started=started,barrier=barrier,capture_slots=len(frames_out),barrier_elapsed=barrier-started,
                    worker_pid=primary.proc.pid,worker_startup=primary.startup,standby_startup=standby.startup if standby else None,
                    video_decoded=sum(bool(x.get('decoder_ready')) for x in frames_out),
                    valid=sum(bool(x.get('evidence_ready')) for x in frames_out),
                    durable=sum(bool(x.get('durable_commit')) for x in frames_out),
                    errors=lane.errors+sum((s.error for s in send.values()),[])+sum((s.error for s in video.values()),[]),
                    evidence_status=dict(Counter(x['evidence_status'] for x in frames_out if x.get('evidence_status'))),
                    browser_transport=view.counts)
        dump(p/'STATUS.json',result);view.run=result
        return result
    except BaseException as e:
        view.errors.append(repr(e));(p/'RUN_EXCEPTION.log').write_text(traceback.format_exc(),encoding='utf8');raise
    finally:
        view.end(lane.events)
        if monitor_started:monitor.close()
        load.close()
        if standby:standby.shutdown()
        if primary is not w and not lane.fault:primary.shutdown()
        if not lane.started_ok:lane.abort_start()
def percentile(vals,p):
    return float(np.percentile(vals,p)) if vals else 1e9
def ready2(r,t='evidence_ready'):
    return bool(r.get(t)) and float(r[t])-float(r['scheduled'])<=.2
def select():
    file=R/'protocol/SELECTION_LOCK.json'
    if file.exists():return j(file)
    by={}
    for arm in (*PLAN['stages'],):
        all1080=[];details=[]
        for i in range(3):
            x=[r for r in rows(R/'runs'/f'DEV{i}_{arm}'/'TIMELINE.csv') if r['source']=='new1080']
            e=[r for r in x if r['requested']=='True'];est=[(float(r['evidence_ready'])-float(r['scheduled']))*1000 for r in e if r.get('evidence_ready')]
            v=[(float(r['decoder_ready'])-float(r['scheduled']))*1000 for r in x if r.get('decoder_ready')]
            details.append(dict(ready=sum(ready2(r) for r in e),durable=sum(ready2(r,'durable_commit') for r in e),
                                missing=len(x)-len(v),p95_e=percentile(est,95),p95_video=percentile(v,95)))
            all1080.extend(e)
        by[arm]=details
    def ranks(arm):
        d=by[arm]
        return min(x['ready'] for x in d),sum(x['ready'] for x in d),sum(x['durable'] for x in d),-percentile([x['p95_e'] for x in d],50)
    prefix=max(('S0','S1','S2','S3','S4'),key=ranks)
    base,video=by['S0'],by['V1']
    vmiss,bmiss=sum(x['missing'] for x in video),sum(x['missing'] for x in base)
    paced=vmiss<bmiss or (vmiss==bmiss and percentile([x['p95_video'] for x in video],50)<percentile([x['p95_video'] for x in base],50))
    flags=PLAN['stages'][prefix]|dict(paced=paced,process_disk=True,isolated_join=True)
    z=dict(protocol_sha256=sha(R/'protocol/EXPERIMENT_LOCK.json'),winner_prefix=prefix,flags=flags,development=by,ranks={s:ranks(s) for s in by})
    dump(file,z);print('S5 LOCK',z['winner_prefix'],z['flags'],sha(file),flush=True);return z
def main():
    from playwright.sync_api import sync_playwright
    p=argparse.ArgumentParser();p.add_argument('--smoke',action='store_true');p.add_argument('--phase',choices=('dev','confirm','all'),default='all');a=p.parse_args()
    cv2.setNumThreads(1)
    index=R/'results/RUN_INDEX.json';done={x['name']:x for x in j(index)} if index.exists() else {}
    chosen=[x for x in PLAN['schedule'] if x['group']=='DEV']+ADDENDUM['schedule']+[x for x in PLAN['schedule'] if x['group']!='DEV']
    if a.phase=='dev':chosen=[x for x in chosen if x['group']=='DEV']
    if a.phase=='confirm':chosen=[x for x in chosen if x['group']!='DEV']
    if a.smoke:
        chosen=[PLAN['schedule'][0]|dict(name='SMOKE_A4_BROWSER',n=75,group='SMOKE')]
    server=Server(8781);w=Worker();w.ready()
    try:
        with sync_playwright() as pl:
            browser=pl.chromium.launch(headless=True,args=['--autoplay-policy=no-user-gesture-required','--disable-background-timer-throttling','--disable-renderer-backgrounding'])
            for c in chosen:
                original=c['name']
                if (R/'runs'/original/'RUN_EXCEPTION.log').exists():
                    c=c|dict(name=original+'_RETRY',retry_of=original)
                if c['name'] in done or (R/'runs'/c['name']/'BROWSER.json').exists():continue
                flags=select()['flags'] if c['arm']=='S5' else ADDENDUM['treatment'] if c['arm']=='J1' else PLAN['stages'][c['arm']]
                view=View(c);server.view=view
                page=browser.new_page(viewport={'width':1200,'height':760});page.goto('http://127.0.0.1:8781/?bench')
                try:
                    with view.cv:assert view.cv.wait_for(lambda:len(view.connected)==2,12)
                    try:result=run_local(c|{'flags':flags},w,view)
                    except BaseException:
                        print('TECHNICAL_FAILURE',c['name'],traceback.format_exc(),flush=True);raise
                    page.wait_for_timeout(1000)
                    d=page.evaluate('window.measurement()');d['mode']='Chromium headless, visible document, canvas + subsequent animation frame'
                    d['browser_version']=browser.version
                    d['document_visibility']=page.evaluate('document.visibilityState')
                    dump(R/'runs'/c['name']/'BROWSER.json',d)
                    if a.smoke:
                        print('SMOKE',result['video_decoded'],result['valid'],[(k,v['painted']) for k,v in d['tracks'].items()],d['errors'],flush=True)
                    else:
                        result['browser']=d['tracks'];done[c['name']]=result;dump(index,list(done.values()))
                        print(c['name'],result['video_decoded'],result['valid'],result['durable'],
                              [d['tracks'][k]['painted'] for k in c['keys']],result['errors'],d['errors'],flush=True)
                finally:page.close()
            browser.close()
    finally:server.close();w.shutdown()
if __name__=='__main__':main()

