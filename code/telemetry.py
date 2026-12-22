import subprocess
import psutil
from threading import Thread,Event
from common import *
class Monitor:
    def __init__(self,out):
        self.out=out;self.stop=Event();self.stats=[];self.proc=psutil.Process();self.peaks={}
        self.job=Thread(target=self.measure)
    def start(self):self.job.start()
    def measure(self):
        psutil.cpu_percent(None);next_gpu=-1;gpu={}
        while not self.stop.is_set():
            t=clock();p=self.proc
            cpus=p.cpu_times();children=p.children(recursive=True)
            i=dict(qpc=t,system_cpu_pct=psutil.cpu_percent(None),python_cpu_s=cpus.user+cpus.system,
                   python_rss_mib=p.memory_info().rss/2**20,child_rss_mib=0,child_cpu_s=0)
            try:
                for k in children:
                    i['child_rss_mib']+=k.memory_info().rss/2**20
                    t2=k.cpu_times();i['child_cpu_s']+=t2.user+t2.system
            except psutil.Error:pass
            if t>=next_gpu:
                try:
                    q=subprocess.run(['nvidia-smi','--query-gpu=utilization.gpu,utilization.encoder,utilization.decoder,memory.used,temperature.gpu',
                        '--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=3,creationflags=FLAGS,check=True)
                    v=q.stdout.strip().split(',')
                    gpu=dict(zip(('gpu_pct','gpu_encode_pct','gpu_decode_pct','gpu_board_mib','gpu_temperature'),[x.strip() for x in v]))
                except (OSError,subprocess.SubprocessError):gpu={}
                next_gpu=t+.7
            self.stats.append(i|gpu)
            self.stop.wait(.18)
    def close(self):
        self.stop.set();self.job.join(5)
        tab(self.out/'TELEMETRY.csv',self.stats)
