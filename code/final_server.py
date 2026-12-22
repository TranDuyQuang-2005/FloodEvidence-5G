"""Local UI adapter. The inherited capture, model, decoder and persistence stay unchanged."""
import argparse
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from threading import Condition
from urllib.parse import parse_qs, urlparse
import re

from PIL import Image
from common import R, B, rows, j
from display import Handler, KEYS, json_bytes
from wic_server import OperatorServer, OperatorHandler

RUN_ID = re.compile(r"^WICUI_[A-Za-z0-9_]{1,100}$")
CHECKPOINT = B / "mvp_02/models/P1_V2/best.pt"


def safe_record(row, t0, source):
    """Return only verified persisted records with useful, explicit relative timestamps."""
    return dict(index=int(row["index"]), frame=int(row["frame"]), source=source,
                capture_ms=(float(row["scheduled"])-t0)*1000,
                pts=float(row["media_pts_s"]), chunk=row["chunk"],
                sha=row["inference_input_sha256"], mask=row["mask_sha256"], persistence="DURABLE")


@lru_cache(maxsize=3)
def stored_view(name):
    parent = R / "runs" / name
    timeline = parent / "TIMELINE.csv"
    if not timeline.is_file() or not (parent/"STATUS.json").is_file():
        raise FileNotFoundError(name)
    status = j(parent/"STATUS.json")
    bundles = {}
    data = []
    for row in rows(timeline):
        if row.get("persistence_status") == "DURABLE" and row.get("evidence_path"):
            data.append(safe_record(row,status["t0"],row["source"]))
            row=dict(row,frame=int(row["frame"]),media_pts_s=float(row["media_pts_s"]))
            bundles[row["source"],int(row["index"])] = (row,None)
    return data,SimpleNamespace(cv=Condition(),bundles=bundles)


def current_history(view):
    with view.cv:
        if view.t0 is None:
            return []
        return [safe_record(row,view.t0,key) for key in KEYS for row in view.history[key].values()
                if row.get("persistence_status") == "DURABLE" and row.get("evidence_path")]


class FinalHandler(OperatorHandler):
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path.startswith("/before"):
            return self.before_page(path)
        if path in ("/archive", "/history", "/evidence", "/compact-status", "/review.js"):
            try:
                self.ui_route(path,parse_qs(url.query))
            except (KeyError,ValueError):
                self.send_error(400)
            except FileNotFoundError:
                self.send_error(404)
            except (ConnectionError,BrokenPipeError):
                return
        else:
            super().do_GET()

    def before_page(self, path):
        if self.server.test_case is None:
            self.send_error(404)
            return
        names = {"/before":"index.html","/before/ui.js":"ui.js","/before/player.js":"player.js","/before/ui.css":"ui.css"}
        name = names.get(path)
        if name is None:
            self.send_error(404)
            return
        source = R/"audit/inherited_ui"/name
        raw = source.read_bytes()
        if path == "/before":
            for ext in ("ui.css","ui.js","player.js"):
                raw = raw.replace(('/'+ext).encode(),('/before/'+ext).encode())
        content = {"html":"text/html","js":"application/javascript","css":"text/css"}[name.split(".")[-1]]
        self.send_blob(raw,content+"; charset=utf-8")

    def ui_route(self,path,query):
        view = self.server.view
        if path == "/review.js":
            self.send_blob((R/"demo/review.js").read_bytes(),"application/javascript; charset=utf-8")
        elif path == "/compact-status":
            self.status(view,query)
        elif path == "/archive":
            recent = sorted((R/"runs").iterdir(),key=lambda p:p.stat().st_mtime,reverse=True)
            playback = [p.name for p in recent if p.name not in self.server.excluded_archive
                        and re.fullmatch(r"WICUI_[0-9]+",p.name) and (p/"STATUS.json").is_file()][:25]
            self.send_blob({"runs":playback})
        else:
            run = query["run"][0]
            if not RUN_ID.fullmatch(run):
                raise ValueError("run")
            live = view and view.case["name"] == run
            if path == "/history":
                self.send_blob({"rows": current_history(view) if live else stored_view(run)[0]})
            else:
                key, slot, kind = query["source"][0], int(query["slot"][0]), query["kind"][0]
                if key not in KEYS or slot < 0 or kind not in ("original","mask","thumbnail"):
                    raise ValueError("asset")
                source_view = view if live else stored_view(run)[1]
                if (key,slot) not in source_view.bundles:
                    raise FileNotFoundError("evidence")
                self.thumbnail = kind == "thumbnail"
                Handler.asset(self,source_view,key,slot,"original" if self.thumbnail else kind)

    def status(self,view,query):
        if view is None:
            self.send_blob({"state":"IDLE","checkpoint":CHECKPOINT.name})
            return
        cursors = {key:int(query.get(key,["-1"])[0]) for key in KEYS}
        packet = view.status_data(None if query.get("metadata") else cursors)
        packet["model_sha256"] = (view.run or {}).get("worker_startup",{}).get("version")
        packet["checkpoint"] = "M2 · P1_V2/best.pt"
        for source in packet["sources"].values():
            previous = source.pop("history")
            best = previous[0] if previous else None
            durable = next((row for row in previous if row["persistence"]=="DURABLE"),None)
            source["last_saved"] = durable["index"] if durable else None
            source["masks"] = [[row["index"],row.pop("preview_mask")] for row in previous if row.get("preview_mask")]
            source["latest"] = best
            source["pts"] = source["pts"].get(best["index"]) if best else None
        body = json_bytes(packet)
        view.ui_poll_bytes += len(body)
        view.ui_polls += 1
        self.send_blob(body,"application/json; charset=utf-8")

    def send_blob(self,obj,content="application/json"):
        if content == "image/png" and getattr(self,"thumbnail",False):
            with Image.open(BytesIO(obj)) as im:
                im.thumbnail((320,180),Image.Resampling.LANCZOS)
                data=BytesIO()
                im.convert("RGB").save(data,format="JPEG",quality=80)
            return super().send_blob(data.getvalue(),"image/jpeg")
        return super().send_blob(obj,content)


class FinalServer(OperatorServer):
    def __init__(self,port,test_case=None):
        self.excluded_archive = set()
        super().__init__(port,test_case)
        self.RequestHandlerClass = FinalHandler


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8784)
    args=parser.parse_args()
    server=FinalServer(args.port)
    try:
        print(f"FloodEvidence 5G on http://localhost:{args.port}/",flush=True)
        server.thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
