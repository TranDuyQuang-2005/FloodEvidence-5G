"""Supervised, idempotent persistence. A commit is visible only after verified ACK."""
from collections import OrderedDict
from multiprocessing import get_context
from queue import Empty,Full
from threading import Event,Lock,Thread
from common import *
def persist_child(pipe,root):
    root=Path(root)
    pipe.send(('READY',os.getpid()))
    try:
        while True:
            job=pipe.recv()
            if job is None:return
            key,body,digest,inject=job
            assert sha(body)==digest
            target=root/(key+'.fep')
            started=clock()
            reused=target.exists()
            if not reused:
                tmp=target.with_suffix('.part')
                with tmp.open('wb') as f:f.write(body);f.flush();os.fsync(f.fileno())
                tmp.replace(target)
            fsync=clock()
            if inject:
                pipe.send(('INJECTION_POINT',key,fsync))
                pipe.recv()
                raise RuntimeError('Expected supervisor termination')
            assert sha(target)==digest
            pipe.send(('COMMIT',key,started,fsync,clock(),reused))
    except EOFError:
        pass
class Persistence:
    def __init__(self,where,mode,events,on_commit,errors):
        self.where=where;self.mode=mode;self.events=events;self.on_commit=on_commit;self.errors=errors
        self.guard=Lock();self.pending=OrderedDict();self.wake=Event();self.done=False;self.injection_done=False
        self.retries=0;self.restarting=False;self.exit_snapshot={};self.ctx=get_context('spawn');self.t=Thread(target=self.run)
    def start(self):
        self.open();self.t.start()
    def open(self):
        self.pipe,child=self.ctx.Pipe()
        self.child=self.ctx.Process(target=persist_child,args=(child,str(self.where)),daemon=True)
        self.child.start();child.close()
        wait_start=clock()
        if not self.pipe.poll(45):
            self.child.terminate();self.child.join(5);self.pipe.close()
            raise TimeoutError('persistence startup exceeded 45 seconds before workload barrier')
        msg=self.pipe.recv();assert msg[0]=='READY',msg
        self.events.append(dict(event='PERSIST_PROCESS_READY',time=clock(),duration_ms=(clock()-wait_start)*1000,pid=self.child.pid))
    def submit(self,r,body):
        key=sha(json.dumps([r['source'],r['chunk'],r['frame'],r['media_pts_s']],separators=(',',':')).encode())
        r['evidence_id']=key
        with self.guard:
            r['durable_queue_depth']=len(self.pending)
            assert key not in self.pending
            if len(self.pending)>=48:
                r['persistence_status']='FAILED_QUEUE_CAP';return
            r['persistence_status']='PENDING';self.pending[key]=(r,body)
        self.wake.set()
    def run(self):
        try:
            while True:
                with self.guard:
                    key=next(iter(self.pending),None)
                    if key is not None:r,body=self.pending[key]
                    self.wake.clear()
                if key is None:
                    if self.done:break
                    self.wake.wait(.12);continue
                threshold=7 if self.mode=='COMBO' else 4
                inject=self.mode in ('PERSIST','COMBO') and int(r['index'])>=threshold*25 and not self.injection_done
                r.setdefault('persistence_first_send',clock())
                self.pipe.send((key,body,r['evidence_hash'],inject))
                if not self.pipe.poll(12):raise TimeoutError('persistence ACK')
                msg=self.pipe.recv()
                if msg[0]=='INJECTION_POINT':
                    now=clock();pid=self.child.pid;self.child.terminate();self.child.join(5);self.pipe.close()
                    assert not self.child.is_alive()
                    self.injection_done=True;self.retries+=1;self.restarting=True
                    self.open();self.restarting=False
                    self.events.append(dict(event='PERSIST_PROCESS_KILL_AFTER_RENAME_BEFORE_ACK',time=now,resumed=clock(),old_pid=pid,new_pid=self.child.pid,key=key))
                    continue
                _,echo,started,published,verified,reused=msg
                assert key==echo
                r.update(writer_start=started,fsync_publish=published,durable_commit=clock(),persistence_readback_worker=verified,
                         persistence_status='DURABLE',evidence_status='COMMITTED',recovered_existing=reused,
                         evidence_path=(self.where/(key+'.fep')).relative_to(R).as_posix())
                with self.guard:self.pending.pop(key)
                self.on_commit(r)
        except BaseException as ex:
            self.errors.append('persistence supervisor: '+repr(ex))
            with self.guard:
                for r,_ in self.pending.values():r['persistence_status']='FAILED_WORKER'
        finally:
            if self.child.is_alive():
                try:self.pipe.send(None);self.child.join(5)
                except (BrokenPipeError,OSError):pass
            if self.child.is_alive():self.child.terminate();self.child.join(5)
            self.pipe.close()
    def close(self):
        self.done=True;self.wake.set();self.t.join(30)
        assert not self.t.is_alive()

