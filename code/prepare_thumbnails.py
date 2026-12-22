"""Build the same verified JPEG derivatives from the authorized local videos."""
import cv2
from PIL import Image
from common import B,R,j,sha,dump

def main():
    sources = j(R / "protocol/EXPERIMENT_LOCK.json")["sources"]
    manifest = j(R / "protocol/THUMBNAIL_REFERENCE.json")
    cache = R / "thumbnail_cache"
    cache.mkdir(exist_ok=True)
    for key, spec in sources.items():
        src = B / spec["path"]
        if sha(src) != manifest["sources"][key] or spec["sha256"] != manifest["sources"][key]:
            raise ValueError(f"Source differs: {key}")
        wanted = {int(name.split("/")[1]): item for name,item in manifest["entries"].items()
                  if name.startswith(key + "/")}
        cap = cv2.VideoCapture(str(src))
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, min(wanted))
            for frame in range(min(wanted), max(wanted)+1):
                ok,bgr = cap.read()
                if not ok: raise RuntimeError(f"Decode failed: {key}, {frame}")
                if frame not in wanted: continue
                item = wanted[frame]
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                if sha(memoryview(rgb).cast("B")) != item["rgb_sha256"]:
                    raise ValueError(f"Decoded RGB differs: {key}, {frame}")
                image = Image.fromarray(rgb)
                image.thumbnail((320,180), Image.Resampling.LANCZOS)
                path = R/item["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                image.save(path, format="JPEG", quality=80)
                if sha(path) != item["jpeg_sha256"]:
                    raise ValueError(f"JPEG differs: {key}, {frame}. Check Pillow/OpenCV versions.")
        finally:
            cap.release()
    tmp = cache/"INDEX.tmp"
    dump(tmp,manifest)
    tmp.replace(cache/"INDEX.json")
    print(f"Verified {len(manifest['entries'])} thumbnails.")
if __name__=="__main__":main()

