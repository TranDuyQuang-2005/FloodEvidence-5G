from pathlib import Path
import csv,json,hashlib,os
import ctypes,threading
from time import perf_counter as clock,sleep
R=Path(__file__).resolve().parents[1]
B=Path(os.environ.get('FLOODEVIDENCE_INPUT_ROOT', R/'local_inputs')).expanduser().resolve()
TA=B/'task_aligned_vision_recovery'
FLAGS=getattr(__import__('subprocess'),'CREATE_NO_WINDOW',0)
for x in ('audit','logs','runs','results','figures','protocol'): (R/x).mkdir(exist_ok=True)
def j(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def dump(p,x):Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
def rows(p):
    with Path(p).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def tab(p,seq,fields=None):
    seq=list(seq)
    fields=fields or list(dict.fromkeys(k for x in seq for k in x))
    with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(seq)
def sha(p):
    if isinstance(p,(bytes,bytearray,memoryview)):return hashlib.sha256(p).hexdigest()
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
_timers=threading.local()
if os.name=='nt':
    _win=ctypes.WinDLL('kernel32',use_last_error=True)
    _win.CreateWaitableTimerExW.argtypes=(ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32)
    _win.CreateWaitableTimerExW.restype=ctypes.c_void_p
    _win.SetWaitableTimer.argtypes=(ctypes.c_void_p,ctypes.POINTER(ctypes.c_longlong),ctypes.c_long,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int)
    _win.WaitForSingleObject.argtypes=(ctypes.c_void_p,ctypes.c_uint32)
    _win.CloseHandle.argtypes=(ctypes.c_void_p,)
    class _Timer:
        def __init__(self):self.handle=_win.CreateWaitableTimerExW(None,None,2,0x1f0003)
        def __del__(self):
            if self.handle:_win.CloseHandle(self.handle)
def pause(t):
    left=t-clock()
    if left<=0:return
    if os.name=='nt':
        if not hasattr(_timers,'t'):_timers.t=_Timer()
        h=_timers.t.handle
        if h:
            due=ctypes.c_longlong(-max(1,round((left-.00012)*1e7)))
            if _win.SetWaitableTimer(h,ctypes.byref(due),0,None,None,0):
                _win.WaitForSingleObject(h,0xffffffff)
                while clock()<t:pass
                return
    sleep(left)
def exact(fd,n):
    b=bytearray()
    while len(b)<n:
        a=fd.read(n-len(b))
        if not a:break
        b.extend(a)
    return bytes(b)
def clip(k):return TA/'data/ugent_video'/(k+'.mp4')
def frames(n,hz,phase=2):return [phase+i*25//hz for i in range(n*hz//25+1) if phase+i*25//hz<n]


