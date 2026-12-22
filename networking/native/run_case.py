"""Preflight or run one archived LTE/NR case in a separate native workspace."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copy2
import subprocess

PUBLIC=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--native-root",type=Path,required=True)
    p.add_argument("--sdk-root",type=Path,required=True)
    p.add_argument("--case",required=True)
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    root=a.native_root.resolve()
    sdk=a.sdk_root.resolve()
    auth=json.loads((PUBLIC/"configs/CASES.json").read_bytes())
    case=next((x for x in auth if x["id"]==a.case),None)
    if case is None: p.error("Unknown case in the archived design.")
    original=PUBLIC/"configs/cases"/a.case/"omnetpp.ini"
    assert sha256(original.read_bytes()).hexdigest()==case["sha256"]
    for name in case["relative_inputs"]:
        if not (root/name).is_file(): p.error(f"Required input missing: {name}")
    fork=root/"results"/"public_release_runs"/a.case
    command=[str(sdk/"omnetpp-6.5.0/bin/opp_run_release"),"-u","Cmdenv","-n",
        os.pathsep.join(str(x) for x in (root/"src",root/"scenarios",sdk/"simu5g-1.9.0/src",
            sdk/"simu5g-1.9.0/simulations",sdk/"simu5g-1.9.0/emulation",sdk/"inet-4.7.0/src")),
        "-l",str(sdk/"inet-4.7.0/src/INET"),"-l",str(sdk/"simu5g-1.9.0/src/simu5g"),
        "-l",str(root/"src/lab01"),"-f","omnetpp.ini","-c","Run","-r","0"]
    if a.check_only:
        print(json.dumps(dict(case=a.case,arguments=command,config_verified=True),ensure_ascii=True))
        return
    fork.mkdir(parents=True,exist_ok=False)
    copy2(original,fork/"omnetpp.ini")
    with (fork/"stdout.log").open("wb") as out,(fork/"stderr.log").open("wb") as err:
        subprocess.run(command,cwd=fork,stdout=out,stderr=err,check=True,timeout=300)
if __name__=="__main__":main()

