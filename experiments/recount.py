"""Recount archived measurements. This command does not run a simulator."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean
import json

ROOT=Path(__file__).resolve().parent/"results"

def read(name):
    with (ROOT/name).open(encoding="utf-8-sig",newline="") as file:
        return list(csv.DictReader(file))

def summarize():
    tasks=read("application_tasks.csv")
    lookup=sum(r["arm"]=="A3" and r["task"]=="T1_LOOKUP" and r["status"]=="PASS" for r in tasks)
    export=sum(r["arm"]=="A3" and r["task"] in ("T9_SINGLE_ZIP","T10_MULTI_ZIP") and r["status"]=="PASS" for r in tasks)
    assert (lookup,export)==(72,74)
    local=read("local_pipeline.csv")
    keys=("window_paint","wrong_slot_overlays","request_total","evidence_ready_200")
    pipeline={k:sum(int(r[k]) for r in local) for k in keys}
    assert list(pipeline.values())==[21000,0,4200,4200],pipeline
    delta=defaultdict(list)
    for row in read("lte_nr_runtime_pairs.csv"):
        key=row["config"],int(row["seed"])
        lte,nr=(int(row[f"{rat}_timely_1000ms"]) for rat in ("lte","nr"))
        assert nr-lte==int(row["nr_minus_lte_timely_1000ms"])
        if key[0]=="B0/R5_5": assert lte==nr==60
        if key[0]=="B1/R2": assert lte==nr==300
        delta[key].append(nr-lte)
    assert len(delta)==6 and all(len(items)==10 for items in delta.values())
    loaded=[delta["B0/R8",seed] for seed in (101,202)]
    assert all(min(g)>0 for g in loaded) and [mean(g) for g in loaded]==[43.9,47]
    vision=[]
    for row in read("vision_agreement.csv"):
        if row["layer"]!="visible_water":continue
        tp,fp,fn,tn=(int(row[k]) for k in ("tp","fp","fn","tn"))
        scores=(tp/(tp+fp+fn),tp/(tp+fn),fp/(fp+tn))
        assert all(abs(x-float(row[k]))<1e-12 for x,k in zip(scores,("micro_iou","micro_recall","micro_fp_rate")))
        vision.append(dict(source=row["source"],model=row["model"],iou=scores[0],recall=scores[1],fpr=scores[2]))
    return dict(retrieval=lookup,export=export,local=pipeline,replay_blocks=sum(map(len,delta.values())),
                high_load_by_seed={seed:dict(positive=sum(x>0 for x in g),mean_gain=mean(g))
                                   for seed,g in zip((101,202),loaded)},vision_agreement=vision)

if __name__=="__main__":
    print(json.dumps(summarize(),indent=2))

