"""Check the frozen workspace inputs and installed execution environment."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import os

ROOT=Path(__file__).resolve().parents[1]
WORKSPACE=Path(os.environ.get('FLOODEVIDENCE_INPUT_ROOT', ROOT/'local_inputs')).expanduser().resolve()
LOCK=ROOT/"protocol/RELEASE_INPUT_LOCK.json"

def digest(path):
    result=sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda:handle.read(1024*1024),b""):
            result.update(chunk)
    return result.hexdigest()

def command(*args):
    return subprocess.check_output(args,text=True,encoding="utf-8",errors="replace",
                                   stderr=subprocess.STDOUT,timeout=25).strip()

def main():
    config=json.loads(LOCK.read_text(encoding="utf8"))
    for item in config["files"]:
        base=ROOT if item["root"]=="release" else WORKSPACE
        path=base/item["path"]
        if not path.is_file() or digest(path)!=item["sha256"]:
            raise RuntimeError("Pinned asset missing or changed: "+str(path))
    import cv2
    import numpy
    import PIL
    import psutil
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable")
    value=(torch.ones((2,2),device="cuda")@torch.ones((2,2),device="cuda")).sum().item()
    if value!=8:
        raise RuntimeError("CUDA smoke computation failed")
    ff=shutil.which("ffmpeg")
    probe=shutil.which("ffprobe")
    if not ff or not probe:
        raise RuntimeError("FFmpeg and ffprobe must be on PATH")
    source=[]
    for item in config["clips"]:
        path=WORKSPACE/item
        data=json.loads(command(probe,"-v","error","-select_streams","v:0","-show_entries",
            "stream=codec_name,width,height,r_frame_rate:format=duration","-of","json",str(path)))
        if len(data["streams"])!=1 or float(data["format"]["duration"])<20:
            raise RuntimeError("Video has no usable 20-second source: "+item)
        command(ff,"-nostdin","-v","error","-i",str(path),"-map","0:v:0","-vf","scale=128:72",
                "-frames:v","2","-an","-c:v","libx264","-threads","1","-f","null","-")
        cap=cv2.VideoCapture(str(path))
        try:
            if not cap.read()[0]:
                raise RuntimeError("OpenCV did not decode source: "+item)
        finally:
            cap.release()
        source.append({"path":item,**data})
    print(json.dumps(dict(python=sys.version.split()[0],executable=sys.executable,torch=torch.__version__,
        device=torch.cuda.get_device_name(0),opencv=cv2.__version__,numpy=numpy.__version__,pillow=PIL.__version__,
        psutil=psutil.__version__,cuda_smoke=value,ffmpeg=ff,ffprobe=probe,
        ffmpeg_version=command(ff,"-version").splitlines()[0],
        checkpoint=config["checkpoint"],clips=source,verified_files=len(config["files"])),ensure_ascii=True))

if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print(str(error),file=sys.stderr)
        sys.exit(1)
