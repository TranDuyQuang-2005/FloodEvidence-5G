"""Use archived native arrivals to release validated fragments into a timed receiver."""
from common import *
from audit import unpack_body
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from model_runtime import Model, clock
from stream import exact, InferenceQueue, serialize, VIDEO_DECODER
import io
import queue
import subprocess
import threading
import time
import numpy as np
from PIL import Image

STOP = object()

def pause_at(when):
    remaining=when-clock()
    if remaining>0.002:
        time.sleep(remaining-0.001)
    while clock()<when:
        pass

def run(case, policy, repeat, units, events, contents, model, executor):
    key=f"{case['id']}_{policy}_r{repeat}"
    folder=R/'results/runs'/key
    folder.mkdir(parents=True)
    video_units=defaultdict(list)
    frame_rows={}
    for unit in units:
        cid, frame=unit['chunk_id'], unit['frame_id']
        row=frame_rows.setdefault((cid,frame),dict(source=cid,frame=frame,
                                   pts_s=frame/25,capture_s=unit['release_s'],outcome='pending'))
        row[unit['mode']+'_unit_id']=unit['unit_id']
        if unit['mode']=='mask':
            row['archived_prediction_sha256']=unit['prediction_sha256']
        else:
            video_units[cid].append(unit)
    for entries in video_units.values():
        entries.sort(key=lambda x:x['frame_id'])
        assert [u['frame_id'] for u in entries]==list(range(len(entries)))
    video_sources=sorted(video_units)
    origin=clock()+.30
    now=lambda:clock()-origin
    telemetry=[]
    packet_delivery=[]
    errors=[]
    workers=[]
    decoders=[]
    evidence=queue.Queue(4)
    # Native arrivals may continue while the app is stalled. Size the replay
    # reservoir to the finite locked trace, then keep the active decoder FIFO at 8.
    archived_mask_count=sum(u['mode']=='mask' for u in units)
    incoming_masks=queue.Queue(archived_mask_count+1)
    display=queue.Queue(8)
    handoff={cid:queue.Queue(8) for cid in video_sources}
    arrived={cid:queue.Queue(len(video_units[cid])+1) for cid in video_sources}
    ai=policy in ['R2','R5_5','R4','R8']
    requests=InferenceQueue(policy,video_sources,now,telemetry) if ai else None
    complete={}
    inflight={}
    next_frame=defaultdict(int)
    commands={}

    def worker(label, fn, *args):
        def entry():
            try:
                fn(*args)
            except BaseException:
                import traceback
                errors.append(dict(worker=label,exception=traceback.format_exc()))
        thread=threading.Thread(target=entry,name=label,daemon=True)
        thread.start()
        workers.append(thread)

    def sink():
        remaining=len(video_sources)
        while remaining:
            row=display.get(timeout=30)
            if row is STOP:
                remaining-=1
            else:
                row['display_s']=now()

    def png_worker():
        while (item:=evidence.get(timeout=30)) is not STOP:
            row,prediction,identity=item
            if prediction.shape!=(720,1280):
                row['resize_start_s']=now()
                prediction=np.asarray(Image.fromarray(prediction.astype(np.uint8)*255).resize(
                    (1280,720),Image.Resampling.NEAREST))>0
                row['resize_end_s']=now()
            serialize(row,prediction,folder,now,identity)
            row['evidence_ready_s']=max(row['evidence_ready_s'],row.get('display_s',row['decoded_s']))
            with requests.cond:
                source=row['source']
                if row['evidence_ready_s']-row['capture_s']<=1:
                    requests.latest_valid[source]=max(requests.latest_valid.get(source,-1),row['capture_s'])
                observed=row['inference_wall_s']+row['disk_end_s']-row['serialize_start_s']
                requests.service=.8*requests.service+.2*observed

    def inference():
        while (item:=requests.take()) is not None:
            row,raw=item
            rgb=np.frombuffer(raw,np.uint8).reshape(row['height'],row['width'],3)
            row['inference_start_s']=now()
            prediction,measured=executor.submit(model.predict,rgb).result()
            row.update(measured)
            row['inference_end_s']=now()
            row['serializer_enqueued_s']=now()
            identity=(row['source'],row['frame'],row['rgb_sha256'],CHECKPOINT)
            evidence.put((row,prediction,identity),timeout=30)
            telemetry.append(dict(t=now(),queue='serialization',event='push',occupancy=evidence.qsize(),
                                  source=row['source'],frame=row['frame']))
        evidence.put(STOP,timeout=30)

    def masks():
        while (item:=incoming_masks.get(timeout=30)) is not STOP:
            unit,meta,payload,ready=item
            row=frame_rows[unit['chunk_id'],unit['frame_id']]
            row['mask_unit_ready_s']=ready
            row['mask_validate_start_s']=now()
            with Image.open(io.BytesIO(payload)) as im:
                assert im.format=='PNG' and im.size==(1280,720)
                array=np.asarray(im.convert('L'))
                assert ((array==0)|(array==255)).all()
            digest=dig(payload)
            assert digest==row['archived_prediction_sha256']==meta['mask_sha256']
            row['source_mask_sha256']=digest
            row['mask_validate_end_s']=now()

    def feed(proc,cid):
        with proc.stdin:
            while (item:=handoff[cid].get(timeout=30)) is not STOP:
                unit,content=item
                row=frame_rows[cid,unit['frame_id']]
                row['decoder_feed_start_s']=now()
                proc.stdin.write(content)
                proc.stdin.flush()
                row['decoder_feed_end_s']=now()

    def dispatch(cid):
        reservoir=arrived[cid]
        active=handoff[cid]
        while True:
            item=reservoir.get(timeout=30)
            if item is STOP:
                active.put(STOP,timeout=30)
                return
            unit,_=item
            row=frame_rows[cid,unit['frame_id']]
            row['decoder_active_queue_offer_s']=now()
            active.put(item,timeout=30)
            row['decoder_active_queue_admitted_s']=now()

    def decode(proc,cid):
        try:
            for unit in video_units[cid]:
                row=frame_rows[cid,unit['frame_id']]
                row['decoder_read_start_s']=now()
                raw=exact(proc.stdout.read,unit['width']*unit['height']*3)
                row['decoded_s']=now()
                assert len(raw)==unit['width']*unit['height']*3,(cid,row['frame'],len(raw))
                digest=dig(raw)
                assert digest==unit['expected_decoded_rgb_sha256'],(cid,row['frame'],digest)
                row.update(rgb_sha256=digest,width=unit['width'],height=unit['height'],
                           source_frame_sha256=unit['source_rgb_frame_sha256'],keyframe=unit['keyframe'],
                           native_body_sha256=unit['body_sha256'],decoded=True)
                display.put(row,timeout=30)
                if ai:
                    requests.offer(row,raw)
            assert not proc.stdout.read(1),f'Unexpected extra decoded frame {cid}'
        finally:
            display.put(STOP,timeout=30)
            if ai:
                requests.finish_source()

    def admit_packet(event, position):
        uid=event['unit_id']
        unit=complete[uid]
        original=contents[uid]
        offset=event['body_offset']
        part=original[offset:offset+event['bytes']]
        assert dig(part)==event['sha256']
        invoked=now()
        packet_delivery.append((position,invoked))
        buffer,offsets,rx_latest=inflight.setdefault(uid,(bytearray(unit['bytes']),set(),0.0))
        assert offset not in offsets and len(part)==event['bytes']
        offsets.add(offset)
        buffer[offset:offset+len(part)]=part
        rx_latest=max(rx_latest,float(event['rx_s']))
        inflight[uid]=(buffer,offsets,rx_latest)
        if len(offsets)!=(unit['bytes']+1159)//1160:
            return
        del inflight[uid]
        assert dig(buffer)==unit['body_sha256']
        meta,payload=unpack_body(buffer)
        assert dig(payload)==meta['payload_sha256']
        cid=unit['chunk_id']
        row=frame_rows[cid,unit['frame_id']]
        kind='mask' if unit['mode']=='mask' else 'video'
        row[kind+'_native_complete_s']=rx_latest
        row[kind+'_body_ready_s']=now()
        if kind=='mask':
            incoming_masks.put_nowait((unit,meta,payload,now()))
        else:
            pending_video[cid][unit['frame_id']]=(unit,payload)
            while next_frame[cid] in pending_video[cid]:
                item=pending_video[cid].pop(next_frame[cid])
                arrived[cid].put_nowait(item)
                row_for_unit=frame_rows[cid,item[0]['frame_id']]
                row_for_unit['receiver_reservoir_depth_after_enqueue']=arrived[cid].qsize()
                next_frame[cid]+=1
                if next_frame[cid]==len(video_units[cid]):
                    # EOF belongs to each prerecorded source, independently of
                    # ongoing native arrivals from other UEs or the mask flow.
                    row_for_unit['source_eof_enqueued_s']=now()
                    arrived[cid].put_nowait(STOP)

    pending_video=defaultdict(dict)
    complete={x['unit_id']:x for x in units}
    try:
        if video_sources:
            worker('display-sink',sink)
        if ai:
            for cid in video_sources:
                (folder/'masks'/cid).mkdir(parents=True)
            worker('png-serializer',png_worker)
            worker('inference-queue',inference)
        if case['policy'] in ['B3','B5']:
            worker('received-mask-validator',masks)
        for cid in video_sources:
            log=(folder/f'{cid}_ffmpeg.log').open('wb')
            command=VIDEO_DECODER[:1]+['-xerror']+VIDEO_DECODER[1:]
            proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log)
            decoders.append((proc,log))
            commands[cid]=command
            worker(f'{cid}:dispatch',dispatch,cid)
            worker(f'{cid}:feed',feed,proc,cid)
            worker(f'{cid}:decode',decode,proc,cid)
        for idx,event in enumerate(events):
            if errors:
                raise RuntimeError(errors)
            pause_at(origin+float(event['rx_s']))
            admit_packet(event,idx)
        assert not inflight and all(not pending for pending in pending_video.values())
        for cid in video_sources:
            assert next_frame[cid]==len(video_units[cid])
        if case['policy'] in ['B3','B5']:
            incoming_masks.put_nowait(STOP)
        for thread in workers:
            thread.join(timeout=30)
        assert not any(thread.is_alive() for thread in workers) and not errors,errors
        assert all(proc.wait(timeout=8)==0 for proc,_ in decoders)
    except BaseException:
        save(folder/'FAILED.json',dict(errors=errors,processed_packets=len(packet_delivery)))
        raise
    finally:
        for proc,log in decoders:
            if proc.poll() is None:
                proc.kill()
            log.close()
    for row in frame_rows.values():
        if case['policy']=='B5':
            v=complete[row['full_unit_id']]
            m=complete[row['mask_unit_id']]
            assert (v['chunk_id'],v['frame_id'],v['source_rgb_frame_sha256'],v['prediction_sha256'])==(
                m['chunk_id'],m['frame_id'],m['source_rgb_frame_sha256'],m['prediction_sha256'])
            row['pair_identity_verified']=True
            row['evidence_ready_s']=max(row['display_s'],row['mask_validate_end_s'])
            row['outcome']='ready_archived_source_mask'
        elif case['policy']=='B4':
            row['outcome']='embedded_overlay_video'
            row['overlay_ready_s']=row['display_s']
        elif case['policy']=='B3':
            row['outcome']='mask_only'
            row['structured_mask_ready_s']=row['mask_validate_end_s']
        elif row.get('pair_identity_verified'):
            row['evidence_ready_s']=max(row['evidence_ready_s'],row['display_s'])
        assert row['outcome']!='pending'
    save(folder/'RUN.json',dict(case=case,receiver_policy=policy,repeat=repeat,rows=list(frame_rows.values()),
                               queues=telemetry,packet_delivery=packet_delivery,decoder_argv=commands,
                               ingress='nonblocking finite trace reservoir; active AU FIFO 8; source-local EOF',
                               run_wall_s=now(),clock='perf_counter relative to native replay origin'))
    print('REPLAY',key,len(frame_rows),len(packet_delivery),flush=True)

def main(sensitivity=False):
    audit=read(R/'results/MAPPING_AUDIT.json')
    assert audit['status']=='PASS','Replay requires full mapping audit'
    sources=defaultdict(list)
    contents={}
    units=read(R/'results/AUDITED_UNITS.json')
    for uid,unit in units.items():
        sources[unit['phase'],unit['policy']].append(unit)
        contents[uid]=(NATIVE/unit['body_path']).read_bytes()
        assert dig(contents[uid])==unit['body_sha256']
    event_groups=defaultdict(list)
    for event in read(R/'results/AUDITED_PACKET_EVENTS.json'):
        event_groups[event['case_id']].append(event)
    for events in event_groups.values():
        events.sort(key=lambda e:(Decimal(e['rx_s']),e['rx_path'],e['rx_line']))
    threading.stack_size(64*1024*1024)
    cases=audit['cases']
    with ThreadPoolExecutor(1) as executor:
        model=executor.submit(Model,3).result()
        low_warm=[executor.submit(model.predict,np.zeros((360,640,3),dtype=np.uint8)).result()[1] for _ in range(3)]
        suffix='_SENSITIVITY' if sensitivity else ''
        save(R/f'results/RUNTIME_SETUP{suffix}.json',dict(model=model.profile,low_warm=low_warm,checkpoint=CHECKPOINT))
        planned=[]
        for repeat in [1,2]:
            order=['LTE','NR'] if repeat==1 else ['NR','LTE']
            for phase,presets in [('smoke',['B0']),('main',['B0','B1','B3','B4','B5'])]:
                for preset in presets:
                    for seed in ([101] if phase=='smoke' else [101,202]):
                        policies=(['R2','R5_5'] if preset in ['B0','B1'] and phase=='main' else
                                  ['R2'] if phase=='smoke' else ['ARCHIVED'])
                        if repeat==2 and (phase=='smoke' or preset not in ['B0','B1']):
                            continue
                        for policy in policies:
                            for rat in order:
                                case=next(x for x in cases if (x['phase'],x['policy'],x['seed'],x['rat'])==(phase,preset,seed,rat))
                                planned.append((case,policy,repeat))
        assert len(planned)==46
        if sensitivity:
            planned=[]
            for preset in ['B0','B1']:
                for seed in [101,202]:
                    order=['LTE','NR'] if seed==101 else ['NR','LTE']
                    for policy in ['R4','R8']:
                        for rat in order:
                            case=next(x for x in cases if (x['phase'],x['policy'],x['seed'],x['rat'])==('main',preset,seed,rat))
                            planned.append((case,policy,1))
            assert len(planned)==16
        save(R/f'results/REPLAY_PLAN{suffix}.json',[(case['id'],policy,rep) for case,policy,rep in planned])
        for case,policy,repeat in planned:
            key=f"{case['id']}_{policy}_r{repeat}"
            if (R/'results/runs'/key/'RUN.json').is_file():
                continue
            run(case,policy,repeat,sources[case['phase'],case['policy']],event_groups[case['id']],
                contents,model,executor)

if __name__=='__main__':
    main('--receiver-sensitivity' in sys.argv)
