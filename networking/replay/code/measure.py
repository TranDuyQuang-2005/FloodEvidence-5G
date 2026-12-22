from common import *
from collections import Counter, defaultdict
from functools import lru_cache
from statistics import mean
from decimal import Decimal
import shutil
import numpy as np
from PIL import Image

LOCK=read(R/'configs/CLOSURE_LOCK.json')

def quantile(values,percent):
    return float(np.quantile(values,percent)) if values else None

def coverage(intervals,start,end):
    covered=0
    last=start
    longest_gap=0
    for left,right in sorted((max(a,start),min(b,end)) for a,b in intervals if a<end and b>start):
        if right<=last:
            continue
        longest_gap=max(longest_gap,left-last)
        covered+=right-max(last,left)
        last=right
    return covered,max(longest_gap,end-last)

def stage_pseudo(rows):
    paths={}
    for x in rows:
        dest=R/'input/pseudo'/x['chunk_id']/f"{x['frame_id']:05}.png"
        if not dest.is_file():
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(OLD/'mvp_05'/x['mask_path'],dest)
        assert sha(dest)==x['mask_sha256']
        paths[x['chunk_id'],x['frame_id']]=dest
    return paths

@lru_cache(maxsize=500)
def pseudo(path):
    return np.asarray(Image.open(path).convert('L'))>0

def paired_diff(rows):
    fields=['decoded_frames','valid_pairs','display_fps','video_500ms_rate','video_freeze_s','frame_age_p95_s','gpu_queue_p95_s',
            'pair_1000ms_rate','pair_age_p95_s','pair_fresh_time_fraction','pair_5hz_bin_coverage',
            'timely_mask_only_1000ms_rate','timely_overlay_1000ms_rate','all_demand_pair_pseudo_utility',
            'pseudo_iou_available','association_errors','longest_no_fresh_pair_s','per_source_ai_service_s']
    groups=defaultdict(list)
    for x in rows:
        groups[(x['phase'],x['native_policy'],x['receiver_policy'],x['seed'],x['repeat'],x['source'])].append(x)
    comparisons=[]
    for group,pair in sorted(groups.items()):
        assert len(pair)==2 and {x['rat'] for x in pair}=={'LTE','NR'}
        lte,nr=sorted(pair,key=lambda x:x['rat'])
        assert lte['requested_frames']==nr['requested_frames']
        row=dict(zip(['phase','native_policy','receiver_policy','seed','repeat','source'],group))
        row.update(requested_frames=lte['requested_frames'],lte_run=lte['run'],nr_run=nr['run'],
                   output_scope=lte['output_scope'])
        for field in fields:
            a,b=lte.get(field),nr.get(field)
            row[f'lte_{field}'],row[f'nr_{field}']=a,b
            row[f'delta_{field}_nr_minus_lte']=b-a if a is not None and b is not None else None
        for deadline in LOCK['sensitivity_s']:
            suffix=f'{round(deadline*1000)}ms_rate'
            for indicator in ['pair','video','structured_mask','embedded_overlay']:
                for label, arm in [('lte',lte),('nr',nr)]:
                    row[f'{label}_{indicator}_{suffix}']=arm[f'{indicator}_{suffix}']
        comparisons.append(row)
    return comparisons

def main():
    audited=read(R/'results/MAPPING_AUDIT.json')
    assert audited['status']=='PASS'
    planned=read(R/'results/REPLAY_PLAN.json')+read(R/'results/REPLAY_PLAN_SENSITIVITY.json')
    runs={path.parent.name:path for path in (R/'results/runs').glob('*/RUN.json')}
    assert set(runs)=={f'{case}_{p}_r{r}' for case,p,r in planned}
    source=read(NATIVE/'results/VISION_FRAME_METRICS.json')
    labels=stage_pseudo(source)
    archived={(x['chunk_id'],x['frame_id']):x for x in source}
    native_events=defaultdict(list)
    for event in read(R/'results/AUDITED_PACKET_EVENTS.json'):
        native_events[event['case_id']].append(event)
    for events in native_events.values():
        events.sort(key=lambda e:(Decimal(e['rx_s']),e['rx_path'],e['rx_line']))
    cached_iou={}
    timeline=[]
    metrics=[]
    transport=[]
    for key,path in sorted(runs.items()):
        run=read(path)
        assert run['ingress']=='nonblocking finite trace reservoir; active AU FIFO 8; source-local EOF'
        case=run['case']
        ev=native_events[case['id']]
        assert len(run['packet_delivery'])==len(ev)
        lateness=[]
        for position,(idx,actual) in enumerate(run['packet_delivery']):
            assert position==idx
            lag=actual-float(ev[idx]['rx_s'])
            assert lag>=-1e-6,(key,idx,lag)
            lateness.append(lag)
        transport.append(dict(run=key,packets=len(ev),app_bytes=sum(x['bytes']+40 for x in ev),
                              injection_p50_ms=1000*quantile(lateness,.5),injection_p95_ms=1000*quantile(lateness,.95),
                              injection_max_ms=1000*max(lateness)))
        for cid in sorted({x['source'] for x in run['rows']}):
            rows=sorted([x for x in run['rows'] if x['source']==cid],key=lambda x:x['frame'])
            assert [x['frame'] for x in rows]==list(range(len(rows)))
            proto=case['policy']
            paired=proto in ['B0','B1','B5']
            bounds=(rows[0]['capture_s'],rows[-1]['capture_s']+.04)
            duration=bounds[1]-bounds[0]
            ages=defaultdict(list)
            pixel=[]
            windows=defaultdict(bool)
            counts=Counter()
            display_intervals=[]
            fresh_intervals=[]
            joint=0.
            for row in rows:
                f=row['frame']
                cap=row['capture_s']
                windows[f//5] |= False
                counts[row['outcome']]+=1
                row.update(run=key,native_policy=proto,receiver_policy=run['receiver_policy'],seed=case['seed'],
                           rat=case['rat'],phase=case['phase'],repeat=run['repeat'])
                for metric,tfield in [('video','display_s'),('pair','evidence_ready_s'),
                                      ('structured_mask','structured_mask_ready_s'),('embedded_overlay','overlay_ready_s')]:
                    if tfield in row:
                        age=row[tfield]-cap
                        assert age>=0
                        ages[metric].append(age)
                        row[metric+'_age_s']=age
                if 'display_s' in row:
                    display_intervals.append((row['display_s'],row['display_s']+.04))
                iou=None
                if row.get('mask_path'):
                    identity=(cid,f,row['mask_sha256'])
                    if identity not in cached_iou:
                        mask=R/row['mask_path']
                        assert sha(mask)==row['mask_sha256']
                        prediction=np.asarray(Image.open(mask).convert('L'))>0
                        expected=pseudo(labels[cid,f])
                        intersection=(prediction&expected).sum()
                        union=(prediction|expected).sum()
                        cached_iou[identity]=float(intersection/union) if union else 1.
                    iou=cached_iou[identity]
                    row['pseudo_iou_measured']=iou
                elif proto in ['B3','B4','B5']:
                    iou=archived[cid,f]['pseudo_iou']
                    row['pseudo_iou_archived_source']=iou
                if iou is not None:
                    pixel.append(iou)
                if 'evidence_ready_s' in row:
                    assert row['pair_identity_verified']
                    if row['pair_age_s']<=1:
                        windows[f//5]=True
                        joint+=iou
                    if row['pair_age_s']<LOCK['fresh_s']:
                        fresh_intervals.append((row['evidence_ready_s'],cap+LOCK['fresh_s']))
                if row.get('inference_start_s') is not None:
                    row['gpu_queue_wait_s']=row['inference_start_s']-row['inference_enqueued_s']
                    assert row['gpu_queue_wait_s']>=0
                timeline.append(row)
            view_covered,video_gap=coverage(display_intervals,*bounds)
            fresh,fresh_gap=coverage(fresh_intervals,*bounds)
            metric=dict(run=key,case_id=case['id'],phase=case['phase'],native_policy=proto,
                        receiver_policy=run['receiver_policy'],repeat=run['repeat'],seed=case['seed'],rat=case['rat'],
                        source=cid,requested_frames=len(rows),decoded_frames=len(ages['video']),
                        valid_pairs=len(ages['pair']),output_scope={'B0':'actual receiver AI full','B1':'actual receiver AI low',
                            'B3':'archived mask-only','B4':'archived embedded overlay video',
                            'B5':'decoded video + archived structured mask'}[proto],
                        video_freeze_s=duration-view_covered if proto!='B3' else None,
                        longest_no_video_s=video_gap if proto!='B3' else None,
                        display_fps=sum(bounds[0]<=x.get('display_s',100)<bounds[1] for x in rows)/duration if proto!='B3' else None,
                        frame_age_p95_s=quantile(ages['video'],.95),frame_age_p50_s=quantile(ages['video'],.5),
                        pair_age_p95_s=quantile(ages['pair'],.95),pair_age_p50_s=quantile(ages['pair'],.5),
                        pair_age_p99_s=quantile(ages['pair'],.99),first_valid_pair_age_s=min((x['evidence_ready_s']-bounds[0]
                              for x in rows if 'evidence_ready_s' in x),default=None),
                        gpu_queue_p95_s=quantile([x['gpu_queue_wait_s'] for x in rows if 'gpu_queue_wait_s' in x],.95),
                        pair_fresh_time_fraction=fresh/duration if paired else None,
                        longest_no_fresh_pair_s=fresh_gap if paired else None,
                        pair_5hz_bin_coverage=sum(windows.values())/len(windows) if paired else None,
                        pseudo_iou_available=mean(pixel) if pixel else None,
                        all_demand_pair_pseudo_utility=joint/len(rows) if paired else None,
                        association_errors=0 if paired else None,scheduled_ai=counts['ready'] if run['receiver_policy']!='ARCHIVED' else None,
                        per_source_ai_service_s=sum(x.get('inference_wall_s',0) for x in rows) if run['receiver_policy']!='ARCHIVED' else None,
                        decoded_without_pair=len(ages['video'])-len(ages['pair']) if paired else None,
                        outcomes=dict(counts))
            for deadline in LOCK['sensitivity_s']:
                suffix=f'{round(deadline*1000)}ms_rate'
                for k,eligible in [('video',proto!='B3'),('pair',paired),('structured_mask',proto=='B3'),('embedded_overlay',proto=='B4')]:
                    metric[f'{k}_{suffix}']=sum(age<=deadline for age in ages[k])/len(rows) if eligible else None
            metric['timely_mask_only_1000ms_rate']=metric['structured_mask_1000ms_rate']
            metric['timely_overlay_1000ms_rate']=metric['embedded_overlay_1000ms_rate']
            metrics.append(metric)
    csvwrite(R/'results/PER_FRAME_REPLAY_TIMELINE.csv',timeline)
    csvwrite(R/'results/PACKET_INJECTION_METRICS.csv',transport)
    csvwrite(R/'results/PER_SOURCE_REPLAY_METRICS.csv',metrics)
    save(R/'results/REPLAY_METRICS.json',metrics)
    save(R/'results/PACKET_INJECTION_METRICS.json',transport)
    diffs=paired_diff(metrics)
    csvwrite(R/'LTE_NR_APPLICATION_COMPARISON.csv',diffs)
    save(R/'results/MATCHED_COMPARISONS.json',diffs)
    print('MEASURED',len(runs),len(timeline),len(metrics),len(diffs),flush=True)

if __name__=='__main__':
    main()
