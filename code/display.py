"""Isolated browser H.264 observer and frame-specific research evidence API."""
import argparse,base64,re,socket,struct,zlib
from collections import OrderedDict,deque
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from io import BytesIO
from threading import Condition,Lock,Thread
from urllib.parse import parse_qs,urlparse
import cv2,numpy as np
from PIL import Image
from common import *
from evidence_lane import unpack
from flv import START
W=struct.Struct('!III')
PLAN=j(R/'protocol/EXPERIMENT_LOCK.json')
OP=j(R/'protocol/OPERATING_LOCK.json')
ROOT=R/'demo'
KEYS=('new720','new1080')
def json_bytes(x):return json.dumps(x,ensure_ascii=False,separators=(',',':')).encode()
class View:
    def __init__(self,case):
        self.case=case;self.cv=Condition();self.q={k:deque() for k in KEYS};self.connected=set()
        self.active=False;self.ended=False;self.t0=None;self.results={}
        self.events=[];self.bundles={};self.inline_masks={};self.history={k:OrderedDict() for k in KEYS}
        self.counts={k:dict(au=0,bytes=0,proxy_socket_bytes=0,high=0,overrun=0) for k in KEYS}
        self.rate={k:deque() for k in KEYS};self.status='WAITING';self.errors=[];self.run=None;self.ui_poll_bytes=0;self.ui_polls=0;self.latest_index={k:-1 for k in KEYS}
    def paused(self):return False
    def begin_capture(self,t0,barrier,started,case):
        self.t0=t0;self.active=True;self.status='RUNNING'
    def video(self,r,data):pass
    def au(self,r,raw):
        at=clock();key=r['source']
        with self.cv:
            q=self.q[key];n=self.counts[key];n['au']+=1;n['bytes']+=len(raw)
            if len(q)>=PLAN['display']['frame_queue']:
                n['overrun']+=1;r['browser_feed_status']='OBSERVER_BACKLOG';return
            q.append((r,raw));n['high']=max(n['high'],len(q));r['browser_au_enqueue']=at
            self.rate[key].append((at,len(raw)))
            while self.rate[key] and self.rate[key][0][0]<at-2:self.rate[key].popleft()
            self.cv.notify_all()
    def evidence(self,r,body):
        key=r['source'];i=int(r['index'])
        with self.cv:
            self.bundles[key,i]=(r,body)
            self.history[key][i]=r
            if self.case.get('app',3)>0:
                m,_,mask,_=unpack(body)
                self.inline_masks[key,i]=dict(data=base64.b64encode(mask).decode('ascii'),w=m['evidence_w'],h=m['evidence_h'],mask_sha256=m['mask_sha256'])
    def commit(self,r):pass
    def end(self,events=()):
        with self.cv:
            self.ended=True;self.active=False;self.status='FINISHED';self.events=list(events);self.cv.notify_all()
    def status_data(self,cursors=None):
        now=clock()
        with self.cv:
            ans=dict(state=self.status,run=self.case['name'],n=self.case['n'],hz=self.case['hz'],
                     millis_to_start=None if self.t0 is None else (self.t0-now)*1000,app=self.case.get('app',3),
                     elapsed=None if self.t0 is None else now-self.t0,errors=list(self.errors),sources={})
            for key in KEYS:
                a=sorted(self.history[key].values(),key=lambda r:r['index'])
                s=[]
                for r in a[-80:][::-1]:
                    s.append(dict(index=r['index'],frame=r['frame'],chunk=r['chunk'],sha=r['joined_rgb_sha256'],
                        source_sha=r['inference_input_sha256'],mask=r['mask_sha256'],
                        capture_ms=(r['scheduled']-self.t0)*1000,
                        age_ms=(now-r['scheduled'])*1000, ready_ms=(r['evidence_ready']-r['scheduled'])*1000,
                        durable_ms=(r['durable_commit']-r['scheduled'])*1000 if r.get('durable_commit') else None,
                        persistence=r.get('persistence_status','PENDING'),i_queue=r.get('infer_queue_depth',0),
                        p_queue=r.get('durable_queue_depth',0)))
                if cursors is not None:
                    for x in s:
                        if x['index']>cursors[key]:x['preview_mask']=self.inline_masks.get((key,x['index']))
                age=s[0]['age_ms'] if s else None
                lane=getattr(self,'operational_lane',None)
                if lane is None:
                    degraded=False
                else:
                    pending=lane.process_disk
                    waiting_generation=lane.generation>0 and (not a or int(a[-1].get('worker_generation',0))<lane.generation)
                    degraded=waiting_generation or bool(pending and pending.restarting)
                ans['sources'][key]=dict(history=s,queue=len(self.q[key]),input_au=self.counts[key]['au'],
                    video_Mbps=sum(n for t,n in self.rate[key] if t>now-1)*8/1e6,
                    evidence_Mbps=sum(r['evidence_wire_bytes'] for r in a[-16:] if r['evidence_ready']>now-1)*8/1e6,
                    updates=sum(r['evidence_ready']>now-1 for r in a[-16:]),
                    status='DEGRADED' if degraded else 'UNKNOWN' if age is None else 'READY' if age<=200 else 'STALE')
            return ans
class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def log_message(self,*args):pass
    def send_blob(self,obj,content='application/json'):
        b=json_bytes(obj) if content=='application/json' else obj
        self.send_response(200);self.send_header('Content-Type',content);self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
    def do_GET(self):
        try:
            u=urlparse(self.path);v=self.server.view;q=parse_qs(u.query)
            if u.path in ('/','/ui.js','/ui.css'):
                name={'/':'index.html'}.get(u.path,u.path[1:])
                self.send_blob((ROOT/name).read_bytes(),{'index.html':'text/html; charset=utf-8','ui.js':'application/javascript; charset=utf-8','ui.css':'text/css; charset=utf-8'}[name]);return
            if u.path=='/recorded':
                self.send_blob((ROOT/'recorded.html').read_bytes(),'text/html; charset=utf-8');return
            if u.path=='/recording.mp4':
                path=R/'figures/SCOPED_CHROMIUM_REPLAY.mp4'
                if not path.exists():self.send_error(404);return
                self.send_blob(path.read_bytes(),'video/mp4');return
            if u.path=='/status':
                cursors={k:int(q[k][0]) for k in KEYS} if all(k in q for k in KEYS) else None
                payload=v.status_data(cursors) if v else dict(state='IDLE',mode='LIVE_LOCAL')
                if v:
                    b=json_bytes(payload);v.ui_poll_bytes+=len(b);v.ui_polls+=1
                    self.send_blob(b,'application/json; charset=utf-8')
                else:self.send_blob(payload)
                return
            if u.path=='/play':
                self.stream(v,q['source'][0]);return
            if u.path=='/asset':
                self.asset(v,q['source'][0],int(q['slot'][0]),q['kind'][0]);return
            self.send_error(404)
        except (BrokenPipeError,ConnectionAbortedError,ConnectionResetError):pass
        except (KeyError,IndexError,ValueError):self.send_error(400)
    def do_POST(self):
        if self.path!='/start' or self.server.launch is None:self.send_error(404);return
        if self.server.launch():self.send_blob(dict(state='RUNNING'))
        else:self.send_error(409)
    def stream(self,v,k):
        if v is None or k not in KEYS:self.send_error(409);return
        self.send_response(200);self.send_header('Content-Type','application/octet-stream')
        self.send_header('Cache-Control','no-store');self.end_headers()
        self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        self.wfile.write(W.pack(0,0,0))
        with v.cv:v.connected.add(k);v.cv.notify_all()
        while True:
            with v.cv:
                v.cv.wait_for(lambda:v.q[k] or v.ended,timeout=1)
                if not v.q[k]:
                    if v.ended:return
                    continue
                r,b=v.q[k].popleft()
            self.wfile.write(W.pack(r['index'],len(b),int(r['idr'])))
            self.wfile.write(b)
            r['browser_au_socket_sent']=clock()
            v.counts[k]['proxy_socket_bytes']+=W.size+len(b)
    def asset(self,v,key,slot,kind):
        with v.cv:r,b=v.bundles[key,slot]
        evidence_path=r.get('evidence_path')
        if not evidence_path:
            self.send_error(409,'Persistence pending');return
        b=(R/evidence_path).read_bytes()
        assert sha(b)==r['evidence_hash']
        m,_,blob,_=unpack(b)
        assert tuple(m['identity'])==(r['source'],r['chunk'],r['frame'],r['media_pts_s'])
        if kind=='original':
            cap=cv2.VideoCapture(str(B/PLAN['sources'][key]['path']))
            try:
                cap.set(cv2.CAP_PROP_POS_FRAMES,int(r['frame']))
                ok,pix=cap.read();assert ok
            finally:cap.release()
            rgb=cv2.cvtColor(pix,cv2.COLOR_BGR2RGB)
            assert sha(memoryview(rgb).cast('B'))==r['inference_input_sha256']
            im=Image.fromarray(rgb)
        else:
            w,h=int(r['evidence_w']),int(r['evidence_h'])
            bits=np.unpackbits(np.frombuffer(zlib.decompress(blob),np.uint8))[:w*h].reshape(h,w)
            if kind=='mask':im=Image.fromarray(bits*255)
            elif kind=='overlay':
                small=cv2.resize(bits,(640,round(640*h/w)),interpolation=cv2.INTER_NEAREST);color=np.zeros((*small.shape,4),np.uint8);color[small!=0]=(43,229,185,98)
                im=Image.fromarray(color)
            else:raise ValueError(kind)
        out=BytesIO();im.save(out,format='PNG',compress_level=1);self.send_blob(out.getvalue(),'image/png')
class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,port):
        super().__init__(('127.0.0.1',port),Handler);self.view=None;self.launch=None
        self.thread=Thread(target=self.serve_forever,daemon=True);self.thread.start()
    def close(self):self.shutdown();self.server_close()


