"""Live release acceptance using locally authorized inputs and real Chromium."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "code"))
from recovery_server import RecoveryServer


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--port", type=int, default=8796)
    args.add_argument("--edge", action="store_true")
    options = args.parse_args()
    if options.port == 8786:
        raise ValueError("The original demo port is reserved.")
    addr = f"http://127.0.0.1:{options.port}"
    server = RecoveryServer(options.port)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, channel="msedge" if options.edge else None)
            page = browser.new_page(viewport={"width":1536,"height":864}, accept_downloads=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(addr, wait_until="domcontentloaded")
            assert page.request.get(addr+"/compact-status?metadata=1").json()["state"] == "IDLE"
            assert not page.locator("#drill").is_checked()
            page.locator("#start").click()
            page.wait_for_function(
                "keys.every(k => window.measurement().tracks[k].painted>30)", timeout=110_000)
            for route in ("field","system","history"):
                page.evaluate("section => location.hash=section", route)
                page.wait_for_function("id=>!document.getElementById(id).hidden", arg=route)
            page.locator("#entries .entry .thumb").first.click(timeout=25000)
            page.wait_for_function(
                "() => document.querySelector('#detail-status').textContent==='Đã lưu và kiểm tra'",
                timeout=22000)
            page.locator("#note").fill("Ghi chú kiểm thử phát hành")
            page.locator("#save-note").click()
            assert "Đã lưu" in page.locator("#note-status").inner_text()
            with page.expect_download(timeout=24000) as dl:
                page.locator("#export-current").click()
            with ZipFile(dl.value.path()) as archive:
                assert archive.testzip() is None
                manifest = json.loads(archive.read("manifest.json"))
                assert manifest["evidence"] and "Ghi chú kiểm thử phát hành" in archive.read("ghi_chu.txt").decode("utf8")
                for record in manifest["evidence"]:
                    images = []
                    for file in record["files"].values():
                        body = archive.read(file["path"])
                        assert sha256(body).hexdigest() == file["sha256"]
                        with Image.open(BytesIO(body)) as im:
                            images.append(im.size)
                    assert len(images) >= 2 and len(set(images)) == 1
            page.wait_for_function("packet?.state === 'FINISHED'",timeout=100000)
            tracks = page.evaluate("window.measurement().tracks")
            status = page.request.get(addr+"/compact-status?metadata=1").json()
            assert not errors and not status["errors"], (errors,status["errors"])
            assert all(v["painted"] > 30 for v in tracks.values())
            print(json.dumps(dict(
                browser=browser.version, state=status["state"], frames={k:v["painted"] for k,v in tracks.items()},
                browser_errors=len(errors), gpu_model_sha256=status["model_sha256"],
                # Export path was exercised in Chromium, not simulated.
                zip_integrity=True, verified_exports=len(manifest["evidence"])
            ),ensure_ascii=True), flush=True)
            browser.close()
    finally:
        server.close()

if __name__=="__main__":
    main()

