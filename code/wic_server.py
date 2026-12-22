"""Serve the operator UI with the scoped observer, encoder, GPU and disk workers."""
import argparse
from http.server import ThreadingHTTPServer
from threading import Lock, Thread
import traceback
from urllib.parse import urlparse

import cv2

from common import R, B, clock, j, rows
from bench import run_local
from display import Handler, View, KEYS
from gpu_worker import Worker

OLD = B / "scoped_operational_validation"
OPERATING = j(R / "protocol/OPERATING_LOCK.json")
BASE = next(case for case in OPERATING["schedule"] if case["name"] == "WARM0_S5_SCOPED")
MEDIA_TYPES = {".js": "application/javascript", ".css": "text/css", ".html": "text/html"}


class OperatorView(View):
    def status_data(self, cursors=None):
        result = super().status_data(cursors)
        lane = getattr(self, "operational_lane", None)
        disk = getattr(lane, "process_disk", None)
        with self.cv:
            result["drill"] = self.case["mode"] == "COMBO"
            result["events"] = [event["event"] for event in (lane.events if lane else self.events)]
            result["storage_recovering"] = bool(disk and disk.restarting)
            for key in KEYS:
                source = result["sources"][key]
                source["saved"] = sum(row.get("persistence_status") == "DURABLE"
                                      for row in self.history[key].values())
                source["pts"] = {row["index"]: row["media_pts_s"]
                                 for row in list(self.history[key].values())[-80:]}
                best = source["history"][0] if source["history"] else None
                source["ai_recovering"] = bool(lane and lane.generation > 0 and
                    (not best or self.history[key][best["index"]].get("worker_generation", 0) < lane.generation))
        return result


class OperatorHandler(Handler):
    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/ui.js", "/ui.css", "/player.js", "/recorded", "/legacy", "/legacy.js", "/legacy.css"):
            old = path.startswith("/legacy")
            if old and not self.server.test_case:
                self.send_error(404)
                return
            names = {"/": "index.html", "/recorded": "recorded.html", "/legacy": "index.html",
                     "/legacy.js": "ui.js", "/legacy.css": "ui.css"}
            source = (OLD if old else R) / "demo" / names.get(path, path[1:])
            raw = source.read_bytes()
            if path == "/legacy":
                raw = raw.replace(b'"ui.css"', b'"/legacy.css"').replace(b'"ui.js"', b'"/legacy.js"')
            self.send_blob(raw, MEDIA_TYPES[source.suffix] + "; charset=utf-8")
        elif path == "/recording.mp4":
            self.send_blob((OLD / "figures/SCOPED_CHROMIUM_REPLAY.mp4").read_bytes(), "video/mp4")
        elif path == "/telemetry-last":
            view = self.server.view
            telemetry = R / "runs" / view.case["name"] / "TELEMETRY.csv" if view else None
            self.send_blob(rows(telemetry)[-1] if telemetry and telemetry.is_file() and telemetry.stat().st_size else {})
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            super().do_GET()

    def do_POST(self):
        if self.path == "/start?drill=1":
            if self.server.start(drill=True):
                self.send_blob({"state": "RUNNING"})
            else:
                self.send_error(409)
        else:
            super().do_POST()


class OperatorServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port, test_case=None):
        cv2.setNumThreads(1)
        super().__init__(("127.0.0.1", port), OperatorHandler)
        self.guard = Lock()
        self.test_case = test_case
        self.launch = self.start
        self.view = None
        self.job = None
        self.thread = Thread(target=self.serve_forever, daemon=True)
        self.thread.start()

    def start(self, drill=False):
        with self.guard:
            if self.job and self.job.is_alive():
                return False
            name = "WICUI_" + str(round(clock() * 1000000))
            case = BASE | dict(name=name, n=500, scope="DEMO", group="WIC_UI",
                               mode="COMBO" if drill else "COLD",
                               run_mode="LIVE_LOCAL_INFERENCE") | (self.test_case or {})
            view_type = View if case.pop("_legacy", False) else OperatorView
            self.view = view = view_type(case)
            self.job = Thread(target=self.pipeline, args=(case, view), name=name)
            self.job.start()
            return True

    def pipeline(self, case, view):
        worker = None
        try:
            with view.cv:
                if not view.cv.wait_for(lambda: len(view.connected) == 2, 20):
                    raise RuntimeError("Both browser video receivers must connect")
            if case["mode"] == "NORMAL":
                worker = Worker()
                worker.ready()
            run_local(case, worker, view)
        except Exception as error:
            (R / "logs" / f'{case["name"]}_EXCEPTION.log').write_text(traceback.format_exc(), encoding="utf-8")
            view.errors.append(str(error))
            view.end()
        finally:
            if worker:
                worker.shutdown()

    def close(self):
        self.shutdown()
        self.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8783)
    args = parser.parse_args()
    server = OperatorServer(args.port)
    try:
        print(f"FloodEvidence 5G: http://localhost:{args.port}/", flush=True)
        server.thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
