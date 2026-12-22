"""UI-only recovery adapter. The capture, inference and writer remain byte-identical."""
import argparse
from bisect import bisect_right, insort
from collections import OrderedDict
from threading import Lock, Thread
from time import perf_counter
from urllib.parse import parse_qs, urlsplit

from commercial_server import CommercialHandler, CommercialServer, cached_thumbnails
from common import B,R,clock,j,sha
from display import KEYS, PLAN, json_bytes
from evidence_lane import unpack
from final_server import CHECKPOINT,RUN_ID,safe_record,stored_view
from wic_server import BASE,OperatorView

CACHE_INDEX=R/"thumbnail_cache/INDEX.json"


def fingerprint(path):
    stat=path.stat()
    return stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns


class RecoveryView(OperatorView):
    def __init__(self,case):
        super().__init__(case)
        self.index={key:[] for key in KEYS}
        self.commit_lock=Lock()
        self.feed=[]
        self.saved={key:0 for key in KEYS}
        self.last_saved={key:None for key in KEYS}

    def evidence(self,row,body):
        # Mask decoding is required by the original feed. It does not belong under the stream condition.
        from base64 import b64encode
        key,slot=row["source"],int(row["index"])
        preview=None
        if self.case.get("app",3)>0:
            meta,_,mask,_=unpack(body)
            preview=dict(data=b64encode(mask).decode("ascii"),w=meta["evidence_w"],h=meta["evidence_h"],
                         mask_sha256=meta["mask_sha256"])
        with self.cv:
            if slot not in self.history[key]:
                insort(self.index[key],slot)
            self.history[key][slot]=row
            self.bundles[key,slot]=row,body
            if preview is not None:self.inline_masks[key,slot]=preview

    def commit(self,row):
        key=row["source"]
        item=safe_record(row,self.t0,key)
        with self.commit_lock:
            self.feed.append(item)
            self.saved[key]+=1
            slot=item["index"]
            if self.last_saved[key] is None or slot>self.last_saved[key]:
                self.last_saved[key]=slot

    def updates_since(self,cursor):
        with self.commit_lock:
            size=len(self.feed)
            return self.feed[cursor:size],size

    def compact(self,cursors):
        now=clock()
        lane=getattr(self,"operational_lane",None)
        disk=getattr(lane,"process_disk",None)
        with self.commit_lock:
            committed=self.saved.copy()
            last_saved=self.last_saved.copy()
        result=dict(state=self.status,run=self.case["name"],n=self.case["n"],hz=self.case["hz"],
                   millis_to_start=None if self.t0 is None else (self.t0-now)*1000,
                   elapsed=None if self.t0 is None else now-self.t0,errors=list(self.errors),
                   app=self.case.get("app",3),drill=self.case["mode"]=="COMBO",
                   events=[event["event"] for event in (lane.events if lane else self.events)],
                   storage_recovering=bool(disk and disk.restarting),
                   model_sha256=(self.run or {}).get("worker_startup",{}).get("version"),
                   checkpoint="M2 · P1_V2/best.pt",sources={})
        pre=perf_counter()
        with self.cv:
            enter=perf_counter()
            copies={}
            for key in KEYS:
                slots=self.index[key]
                best=self.history[key][slots[-1]].copy() if slots else None
                tail=[(self.history[key][i]["evidence_ready"],self.history[key][i]["evidence_wire_bytes"])
                      for i in slots[-16:]]
                masks=[]
                if cursors is not None:
                    start=max(0,len(slots)-80,bisect_right(slots,cursors[key]))
                    masks=[[i,self.inline_masks[key,i]] for i in slots[start:] if (key,i) in self.inline_masks]
                copies[key]=(best,tail,masks,len(self.q[key]),self.counts[key]["au"],tuple(self.rate[key]))
        self.compact_lock_sample=((enter-pre)*1000,(perf_counter()-enter)*1000)
        for key,(best,tail,masks,queue,au,rate) in copies.items():
            latest=None;age=None
            if best is not None:
                age=(now-best["scheduled"])*1000
                latest=dict(index=best["index"],frame=best["frame"],chunk=best["chunk"],
                    sha=best["joined_rgb_sha256"],source_sha=best["inference_input_sha256"],mask=best["mask_sha256"],
                    capture_ms=(best["scheduled"]-self.t0)*1000,age_ms=age,
                    ready_ms=(best["evidence_ready"]-best["scheduled"])*1000,
                    durable_ms=(best["durable_commit"]-best["scheduled"])*1000 if best.get("durable_commit") else None,
                    persistence=best.get("persistence_status","PENDING"),i_queue=best.get("infer_queue_depth",0),
                    p_queue=best.get("durable_queue_depth",0))
            ai=bool(lane and lane.generation>0 and (not best or best.get("worker_generation",0)<lane.generation))
            updates=[count for stamp,count in tail if stamp>now-1]
            result["sources"][key]=dict(queue=queue,input_au=au,
                video_Mbps=sum(n for stamp,n in rate if stamp>now-1)*8/1e6,
                evidence_Mbps=sum(updates)*8/1e6,updates=len(updates),
                status="DEGRADED" if ai or result["storage_recovering"] else
                    "UNKNOWN" if age is None else "READY" if age<=200 else "STALE",
                saved=committed[key],pts=best["media_pts_s"] if best else None,ai_recovering=ai,
                latest=latest,masks=masks,last_saved=last_saved[key])
        return result


class StaleAsset(Exception):
    """Durable record or its source no longer matches the originally validated asset."""


class RecoveryHandler(CommercialHandler):
    def do_GET(self):
        url=urlsplit(self.path)
        start=perf_counter()
        path=url.path
        try:
            query=parse_qs(url.query)
            if path=="/timeline":
                self.timeline(query)
            elif path=="/compact-status" and isinstance(self.server.view,RecoveryView):
                self.status(self.server.view,query)
            elif path=="/evidence" and query.get("kind")==["thumbnail"]:
                self.thumbnail_response(query)
            else:
                super().do_GET()
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            return
        except (StaleAsset,AssertionError):
            self.send_error(409,"Evidence changed or failed integrity verification")
        except (ValueError,KeyError,IndexError):
            self.send_error(400)
        except FileNotFoundError:
            self.send_error(404)
        finally:
            if path in ("/timeline","/compact-status","/history","/evidence"):
                self.server.routes.append(dict(path=path,kind=(query.get("kind") or [""])[0],
                    wall_ms=(perf_counter()-start)*1000))

    def timeline(self,query):
        run=query["run"][0]
        after=int(query.get("after",["0"])[0])
        if not RUN_ID.fullmatch(run) or after<0:raise ValueError("timeline cursor")
        view=self.server.view
        if isinstance(view,RecoveryView) and view.case["name"]==run:
            items,size=view.updates_since(after)
            final=view.ended
        else:
            snapshot,_=stored_view(run)
            items,size=snapshot[after:],len(snapshot)
            final=True
        if after>size:
            self.send_error(409,"Cursor newer than evidence list")
            return
        self.send_blob(dict(run=run,rows=items,next=size,final=final,
                            asset_epoch=self.server.derivative_epoch()))

    def status(self,view,query):
        if not isinstance(view,RecoveryView):
            return super().status(view,query)
        cursors=None if query.get("metadata") else {key:int(query.get(key,["-1"])[0]) for key in KEYS}
        start=perf_counter()
        payload=view.compact(cursors)
        serialization=perf_counter()
        body=json_bytes(payload)
        serialized=perf_counter()
        view.ui_poll_bytes+=len(body)
        view.ui_polls+=1
        wait,hold=view.compact_lock_sample
        self.server.phases.append(dict(endpoint="compact-status",snapshot_ms=(serialization-start)*1000,
            status_view_wait_ms=wait,status_view_hold_ms=hold,serialization_ms=(serialized-serialization)*1000))
        self.send_blob(body,"application/json; charset=utf-8")

    def thumbnail_response(self,query):
        run,key,slot=query["run"][0],query["source"][0],int(query["slot"][0])
        if not RUN_ID.fullmatch(run) or key not in KEYS or slot<0:raise ValueError("thumbnail identity")
        active=self.server.view
        view=active if active and active.case["name"]==run else stored_view(run)[1]
        wait=perf_counter()
        with view.cv:
            enter=perf_counter()
            row=view.bundles[key,slot][0].copy()
        timings=dict(endpoint="thumbnail",view_lock_wait_ms=(enter-wait)*1000,
                     view_lock_hold_ms=(perf_counter()-enter)*1000)
        if row.get("persistence_status")!="DURABLE" or not row.get("evidence_path"):
            self.send_error(425,"Evidence has not become durable")
            return
        derivative=cached_thumbnails().get(key+"/"+str(row["frame"]))
        if not derivative:
            if active and not active.ended:
                self.send_error(425,"Derived thumbnail will remain available after capture")
                return
            with self.server.thumbnail_fallback_lock:
                self.server.thumbnail_fallbacks+=1
                return super().do_GET()
        if derivative["rgb_sha256"]!=row["inference_input_sha256"]:
            raise StaleAsset("source RGB changed")
        jpeg=self.server.verified_asset(run,key,slot,row,derivative,timings)
        t=perf_counter()
        self.send_blob(jpeg,"image/jpeg")
        timings["http_send_ms"]=(perf_counter()-t)*1000
        self.server.phases.append(timings)
        self.server.thumbnail_hits+=1


class RecoveryServer(CommercialServer):
    def __init__(self,port,test_case=None):
        self.routes=[]
        self.phases=[]
        self.verified=OrderedDict()
        self.verification_lock=Lock()
        self.thumbnail_fallback_lock=Lock()
        cache=j(CACHE_INDEX)
        self.cache_stamp=fingerprint(CACHE_INDEX)
        self.derivatives={}
        for entry in cache["entries"].values():
            path=R/entry["path"]
            before=fingerprint(path)
            image=path.read_bytes()
            if sha(image)!=entry["jpeg_sha256"] or fingerprint(path)!=before:
                raise StaleAsset("thumbnail derivative changed before capture")
            self.derivatives[entry["path"]]=before,image
        self.source_stamps={}
        for key,metadata in PLAN["sources"].items():
            path=B/metadata["path"]
            original=fingerprint(path)
            if sha(path)!=cache["sources"][key] or fingerprint(path)!=original:
                raise StaleAsset("source clip differs from the verified derivative input")
            self.source_stamps[key]=path,original
        super().__init__(port,test_case)
        self.RequestHandlerClass=RecoveryHandler

    def start(self,drill=False):
        # The original case, pipeline, worker and COMBO fault injection are retained.
        with self.guard:
            if self.job and self.job.is_alive():return False
            case=BASE | dict(name="WICUI_"+str(round(clock()*1000000)), n=500, scope="DEMO",
                group="WIC_UI", mode="COMBO" if drill else "COLD",
                run_mode="LIVE_LOCAL_INFERENCE") | (self.test_case or {})
            self.view=view=RecoveryView(case)
            self.job=Thread(target=self.pipeline,args=(case,view),name=case["name"])
            self.job.start()
            return True

    def derivative_epoch(self):
        paths=[CACHE_INDEX,*(path for path,_ in self.source_stamps.values())]
        try:
            return sha(repr([fingerprint(path) for path in paths]).encode())[:24]
        except FileNotFoundError:
            return "missing"

    def verified_asset(self,run,key,slot,row,derivative,timings):
        identity=key,row["chunk"],int(row["frame"]),float(row["media_pts_s"])
        proof=(run,slot,identity,row["evidence_path"],row["evidence_hash"],
               row["inference_input_sha256"],row["mask_sha256"],derivative["jpeg_sha256"])
        src,locked_source=self.source_stamps[key]
        bundle_path=R/row["evidence_path"]
        jpeg_path=R/derivative["path"]
        start=perf_counter()
        if fingerprint(src)!=locked_source or fingerprint(CACHE_INDEX)!=self.cache_stamp:
            with self.verification_lock:self.verified.clear()
            raise StaleAsset("source video or derivative index changed")
        versions=fingerprint(bundle_path),fingerprint(jpeg_path)
        with self.verification_lock:
            saved=self.verified.get(proof)
            if saved and saved[0]==versions:self.verified.move_to_end(proof)
        timings["fingerprint_ms"]=(perf_counter()-start)*1000
        if saved and saved[0]==versions:
            timings["memo_hit"]=1
            return saved[1]
        if saved:
            with self.verification_lock:self.verified.pop(proof,None)
        timings["memo_hit"]=0
        t=perf_counter();body=bundle_path.read_bytes()
        timings["bundle_read_ms"]=(perf_counter()-t)*1000
        t=perf_counter()
        if sha(body)!=row["evidence_hash"]:raise StaleAsset("bundle hash changed")
        timings["bundle_sha256_ms"]=(perf_counter()-t)*1000
        t=perf_counter();meta,_,_,_=unpack(body)
        if (tuple(meta["identity"])!=identity or meta["input_rgb_sha256"]!=derivative["rgb_sha256"]
            or meta["mask_sha256"]!=row["mask_sha256"]):
            raise StaleAsset("bundle identity changed")
        timings["unpack_identity_ms"]=(perf_counter()-t)*1000
        t=perf_counter()
        stored=self.derivatives.get(derivative["path"])
        if not stored or stored[0]!=versions[1]:
            # A changed derivative is verified against the locked content before it can be re-admitted.
            jpeg=jpeg_path.read_bytes()
            timings["jpeg_read_ms"]=(perf_counter()-t)*1000
            t=perf_counter()
            if sha(jpeg)!=derivative["jpeg_sha256"]:raise StaleAsset("JPEG hash changed")
            timings["jpeg_sha256_ms"]=(perf_counter()-t)*1000
        else:
            jpeg=stored[1]
            timings["jpeg_memo_ms"]=(perf_counter()-t)*1000
        if (fingerprint(bundle_path),fingerprint(jpeg_path))!=versions or fingerprint(src)!=locked_source:
            raise StaleAsset("asset changed during verification")
        with self.verification_lock:
            self.verified[proof]=versions,jpeg
            while len(self.verified)>192:self.verified.popitem(last=False)
        return jpeg

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8796)
    args=parser.parse_args()
    server=RecoveryServer(args.port)
    try:
        print(f"FloodEvidence 5G: http://localhost:{args.port}/",flush=True)
        server.thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
