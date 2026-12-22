"""Keep FFmpeg framing unchanged while requesting larger Windows pipe buffers."""
import ctypes,msvcrt,os,subprocess
from common import FLAGS
def pair(n):
    a=ctypes.c_void_p();b=ctypes.c_void_p()
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.CreatePipe.argtypes=[ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p,ctypes.c_uint32]
    api.CreatePipe.restype=ctypes.c_int
    if not api.CreatePipe(ctypes.byref(a),ctypes.byref(b),None,n):raise ctypes.WinError(ctypes.get_last_error())
    f1=msvcrt.open_osfhandle(a.value,os.O_RDONLY|os.O_BINARY)
    f2=msvcrt.open_osfhandle(b.value,os.O_WRONLY|os.O_BINARY)
    return os.fdopen(f1,'rb',buffering=0),os.fdopen(f2,'wb',buffering=0)
def popen(a,massive_in=True,massive_out=True,stderr=None):
    ir=iw=orr=ow=None
    try:
        if massive_in:ir,iw=pair(4*1024*1024)
        if massive_out:orr,ow=pair(4*1024*1024)
        proc=subprocess.Popen(a,stdin=ir if ir else subprocess.PIPE,
            stdout=ow if ow else subprocess.DEVNULL,stderr=stderr,bufsize=0,creationflags=FLAGS)
        if iw:proc.stdin=iw
        if orr:proc.stdout=orr
        return proc
    except BaseException:
        for f in (iw,orr):
            if f:f.close()
        raise
    finally:
        for f in (ir,ow):
            if f:f.close()
