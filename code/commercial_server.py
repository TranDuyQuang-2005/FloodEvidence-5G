"""Serve the commercial view without changing the 8784 execution pipeline."""
import argparse
import subprocess
from functools import lru_cache
from urllib.parse import parse_qs,urlparse

from common import R,j,rows,sha
from final_server import FinalHandler,FinalServer,RUN_ID,stored_view
from evidence_lane import unpack

MIME={"html":"text/html; charset=utf-8","js":"application/javascript; charset=utf-8",
      "css":"text/css; charset=utf-8","woff2":"font/woff2","mp4":"video/mp4"}
STATIC={"/components.js","/evidence.js","/recorded/fallback.mp4",
        "/fonts/fonts.css","/fonts/inter-vietnamese.woff2","/fonts/inter-latin-ext.woff2",
        "/fonts/inter-latin.woff2"}
BEFORE={"/before":"index.html","/before/ui.css":"ui.css","/before/ui.js":"ui.js",
        "/before/player.js":"player.js","/before/review.js":"review.js"}


@lru_cache(maxsize=1)
def cached_thumbnails():
    path=R/"thumbnail_cache/INDEX.json"
    return j(path)["entries"] if path.is_file() else {}


def verified_thumbnail(server,query):
    run=query.get("run",[""])[0]
    if not RUN_ID.fullmatch(run) or query.get("kind")!=["thumbnail"]:
        return None
    key=query.get("source",[""])[0]
    slot=int(query.get("slot",["-1"])[0])
    live=server.view
    try:
        view=live if live and live.case["name"]==run else stored_view(run)[1]
        with view.cv:
            entry=view.bundles.get((key,slot))
            if not entry:return None
            row=entry[0].copy()
    except FileNotFoundError:
        return None
    if row.get("persistence_status")!="DURABLE" or not row.get("evidence_path"):
        return None
    derivative=cached_thumbnails().get(key+"/"+str(row["frame"]))
    if not derivative or derivative["rgb_sha256"]!=row["inference_input_sha256"]:
        return None
    bundle=(R/row["evidence_path"]).read_bytes()
    assert sha(bundle)==row["evidence_hash"]
    meta,_,_,_=unpack(bundle)
    assert tuple(meta["identity"])==(key,row["chunk"],int(row["frame"]),float(row["media_pts_s"]))
    assert meta["input_rgb_sha256"]==derivative["rgb_sha256"]
    jpeg=(R/derivative["path"]).read_bytes()
    assert sha(jpeg)==derivative["jpeg_sha256"]
    return jpeg


@lru_cache(maxsize=1)
def gpu_name():
    try:
        output=subprocess.check_output(["nvidia-smi","--query-gpu=name","--format=csv,noheader"],
                                       text=True,timeout=3,stderr=subprocess.DEVNULL)
        names=[name.strip() for name in output.splitlines() if name.strip()]
        return names[0] if len(names)==1 else None
    except (OSError,subprocess.SubprocessError):
        return None


@lru_cache(maxsize=4)
def completed_metrics(run):
    base=R/"runs"/run
    settings=j(base/"STATUS.json")
    data=rows(base/"TIMELINE.csv")
    def p95(values):
        if not values:return None
        ranked=sorted(values)
        x=.95*(len(ranked)-1)
        i=int(x)
        return ranked[i]+(x-i)*(ranked[min(i+1,len(ranked)-1)]-ranked[i])
    out={}
    for key in settings["keys"]:
        cohort=[x for x in data if x["source"]==key and x["requested"]=="True"]
        def fit(column):
            return [(float(x[column])-float(x["scheduled"]))*1000 for x in cohort if x.get(column)]
        ready=fit("evidence_ready");durable=fit("durable_commit")
        out[key]={"ready_p95":p95(ready),"durable_p95":p95(durable),"ready_200":sum(x<=200 for x in ready),
                  "requested":len(cohort)}
    return dict(sources=out,run=run,gpu=settings.get("worker_startup",{}).get("gpu"),
                gpu_name=gpu_name() if settings.get("worker_startup",{}).get("gpu")=="cuda" else None,
                model=settings.get("worker_startup",{}).get("version"),
                n=settings.get("n"), hz=settings.get("hz"))


class CommercialHandler(FinalHandler):
    def before_page(self,path):
        if self.server.test_case is None or path not in BEFORE:
            self.send_error(404);return
        name=BEFORE[path]
        data=(R/"audit/inherited_ui"/name).read_bytes()
        if path=="/before":
            for file in tuple(BEFORE.values())[1:]:
                data=data.replace(('"/'+file+'"').encode(),('"/before/'+file+'"').encode())
        self.send_blob(data,MIME[name.rsplit(".",1)[1]])

    def do_GET(self):
        parsed=urlparse(self.path);path=parsed.path
        try:
            if path in STATIC:
                src=R/"recorded/FLOODEVIDENCE_8784_BAN_GHI.mp4" if path=="/recorded/fallback.mp4" else R/"demo"/path[1:]
                if not src.is_file():
                    self.send_error(404)
                    return
                self.send_blob(src.read_bytes(),MIME[src.suffix[1:]])
            elif path=="/evidence" and parse_qs(parsed.query).get("kind")==["thumbnail"]:
                try:
                    cached=verified_thumbnail(self.server,parse_qs(parsed.query))
                except (AssertionError,OSError,ValueError,KeyError):
                    cached=None
                with self.server.guard:
                    if cached:self.server.thumbnail_hits+=1
                    else:self.server.thumbnail_fallbacks+=1
                if cached:
                    self.send_blob(cached,"image/jpeg")
                else:
                    super().do_GET()
            elif path=="/session-metrics":
                run=parse_qs(parsed.query).get("run",[""])[0]
                if not RUN_ID.fullmatch(run):
                    self.send_error(400);return
                try:
                    self.send_blob(completed_metrics(run))
                except FileNotFoundError:
                    self.send_blob({"run":run,"sources":{}})
            else:
                super().do_GET()
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            return


class CommercialServer(FinalServer):
    def __init__(self,port,test_case=None):
        super().__init__(port,test_case)
        self.thumbnail_hits=0
        self.thumbnail_fallbacks=0
        self.RequestHandlerClass=CommercialHandler

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8785)
    args=parser.parse_args()
    server=CommercialServer(args.port)
    try:
        print(f"FloodEvidence 5G: http://localhost:{args.port}/",flush=True)
        server.thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
