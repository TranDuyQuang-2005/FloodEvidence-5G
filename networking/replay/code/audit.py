"""Verify and stage exact historical application packets and their archived payload bytes."""
from common import *
from collections import Counter, defaultdict
from decimal import Decimal
import re
import shutil
import struct

P = OLD/'mvp_05'
Q = OLD/'mvp_05_1'

def index(path):
    return {name:digest for digest,name in (line.split('  ',1) for line in path.read_text(encoding='utf-8-sig').splitlines())}

def stage_files():
    copied={}
    for version, base in [('mvp05',P),('mvp05_1',Q)]:
        checks=index(base/'CHECKSUMS.sha256')
        if version=='mvp05':
            targets=['configs/LOCKED_PROTOCOL.json','configs/NATIVE_CASES.json','configs/NATIVE_INPUT_LOCK.json',
                     'configs/base.ini','provenance/NATIVE_ATTEMPTS.json','src/ReplayUdpApp.cc',
                     'inputs/UNITS.json','inputs/PACKETS.json','inputs/empty.trace',
                     'NATIVE_SIMULATION_REPORT.md','sources/FLOODWATER_LICENSE.txt',
                     'results/VISION_FRAME_METRICS.json','results/ENCODED_VISION.csv']
            targets += [p.relative_to(base).as_posix() for p in (base/'inputs/traces').glob('*.trace')]
            targets += [x['body_path'] for x in read(base/'inputs/UNITS.json')]
            for attempt in read(base/'provenance/NATIVE_ATTEMPTS.json'):
                rel=Path(attempt['folder'])
                targets += [(rel/name).as_posix() for name in ['omnetpp.ini','EXECUTION.json','run.sca','actual_bearers.csv','scheduler_path.csv']]
                targets += [p.relative_to(base).as_posix() for p in (base/rel).glob('events_*.csv')]
            targets += [p.relative_to(base).as_posix() for p in (base/'outputs/encoded').glob('*/*_AU.json')]
        else:
            targets=['MVP_05_1_SUMMARY.md','GO_NO_GO_REPORT.md','TIMESTAMP_CONTRACT.md','PER_FRAME_TIMELINE.csv',
                     'PRIOR_ART_CONTRIBUTION_MATRIX.csv','code/stream.py','code/frozen_model.py','code/model_runtime.py',
                     'models/P1_V3_best.pt','configs/LOCKED_PROTOCOL.json','configs/SOURCES.json']
        for rel in dict.fromkeys(targets):
            dest=R/'input'/version/rel
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(base/rel,dest)
            digest=sha(dest)
            assert digest==checks[rel],(version,rel,digest)
            copied[f'{version}/{rel}']=digest
    save(R/'results/STAGED_HASHES.json',copied)
    for rel in ['models/P1_V3_best.pt','code/stream.py','code/frozen_model.py','code/model_runtime.py',
                'configs/LOCKED_PROTOCOL.json','configs/SOURCES.json']:
        assert sha(R/rel)==copied['mvp05_1/'+rel],rel
    assert sha(R/'models/P1_V3_best.pt')==CHECKPOINT
    return copied

def packet_key(row):
    return tuple(int(row[x]) for x in ('ue','flow','file_id','chunk_id'))

def unpack_body(blob):
    length=struct.unpack_from('!I',blob,0)[0]
    return json.loads(blob[4:4+length]),blob[4+length:]

def nal_types(au):
    return [m[1]&31 for m in re.findall(rb'\x00\x00(?:\x00)?\x01(.)',au,flags=re.S) for m in [(0,m[0])]]

def ledger(path):
    with path.open(newline='',encoding='utf-8-sig') as stream:
        yield from csv.DictReader(stream)

def validate():
    staged=R/'results/STAGED_HASHES.json'
    copied=read(staged) if staged.is_file() else stage_files()
    if staged.is_file():
        for rel,digest in copied.items():
            assert sha(R/'input'/rel)==digest,rel
    native=read(NATIVE/'configs/NATIVE_INPUT_LOCK.json')
    for rel, expected in native.items():
        if 'mvp05/'+rel in copied:
            assert copied['mvp05/'+rel]==expected,rel
    units={x['unit_id']:x for x in read(NATIVE/'inputs/UNITS.json')}
    assert len(units)==2000
    by_unit=defaultdict(list)
    by_profile=defaultdict(dict)
    for packet in read(NATIVE/'inputs/PACKETS.json'):
        unit=units[packet['unit_id']]
        key=packet_key(packet)
        group=by_profile[(unit['phase'],unit['policy'])]
        assert key not in group and packet['ue']==unit['ue'] and packet['flow']==unit['flow']
        assert packet['release_s']==unit['release_s']
        group[key]=packet
        by_unit[unit['unit_id']].append(packet)
    original_predictions={(x['chunk_id'],x['frame_id']):x for x in read(NATIVE/'results/VISION_FRAME_METRICS.json')}
    access={}
    for path in (NATIVE/'outputs/encoded').glob('*/*_AU.json'):
        for row in read(path):
            access[(row['chunk_id'],row['mode'],row['frame_id'])]=row
    audited_units=[]
    for name,unit in units.items():
        original=(NATIVE/unit['body_path']).read_bytes()
        assert len(original)==unit['bytes'] and dig(original)==unit['body_sha256']
        parts=sorted(by_unit[name],key=lambda x:x['body_offset'])
        offset=0
        for idx,part in enumerate(parts):
            assert part['body_offset']==offset and part['bytes']==min(1160,len(original)-offset)
            assert dig(original[offset:offset+part['bytes']])==part['packet_payload_sha256']
            assert part['chunk_id']==(idx if unit['flow'] else 0)
            assert unit['flow']==0 or part['file_id']==unit['frame_id']
            offset+=part['bytes']
        assert offset==len(original)
        meta,payload=unpack_body(original)
        cid,mode,frame=unit['chunk_id'],unit['mode'],unit['frame_id']
        assert len(payload)==unit['payload_bytes'] and len(original)-len(payload)==unit['metadata_bytes']
        source=original_predictions[cid,frame]
        assert (meta['source_id'],meta['frame_id'],meta['component'],meta['paired_source_frame_id'])==(cid,frame,mode,frame)
        assert meta['schema']=='FloodEvidence/5-replay' and meta['model_sha256']==CHECKPOINT
        assert meta['capture_pts_s']==frame/25 and meta['replay_capture_s']==unit['release_s']==1+frame/25
        assert source['frame_sha256']==meta['source_rgb_frame_sha256']==unit['source_rgb_frame_sha256']
        assert source['prediction_sha256']==unit['prediction_sha256'] and dig(payload)==meta['payload_sha256']
        if mode in ['mask','overlay']:
            assert meta['mask_sha256']==unit['prediction_sha256']
        if mode=='mask':
            assert dig(payload)==meta['mask_sha256']
            types=[]
        else:
            au=access[cid,mode,frame]
            assert dig(payload)==au['payload_sha256'] and len(payload)==au['bytes']
            assert unit['expected_decoded_rgb_sha256']==au['decoded_rgb_sha256'] and unit['keyframe']==au['keyframe']
            assert abs(au['pts_s']-meta['capture_pts_s'])<1e-8
            types=nal_types(payload)
            assert (5 in types)==unit['keyframe'] and bool({1,5}&set(types)),(name,types)
            if unit['keyframe']:
                assert {7,8}.issubset(types),(name,types)
            unit.update(width=au['width'],height=au['height'],pts_s=au['pts_s'])
        audited_units.append(dict(unit_id=name,source_id=cid,frame_id=frame,mode=mode,fragments=len(parts),
                                  payload_sha256=meta['payload_sha256'],body_sha256=unit['body_sha256'],
                                  decoded_rgb_sha256=unit['expected_decoded_rgb_sha256'],nal_types=types))
    cases=read(NATIVE/'configs/NATIVE_CASES.json')
    archived=read(NATIVE/'provenance/NATIVE_ATTEMPTS.json')
    assert len(archived)==len(cases)==22
    assert [x['case'] for x in archived]==cases
    audited_cases=[]
    all_scheduled=[]
    for a in archived:
        case=a['case']
        folder=NATIVE/a['folder']
        assert a['exit_code']==0 and a['status']=='PROCESS_COMPLETED'
        execution=read(folder/'EXECUTION.json')
        assert execution['case']==case and execution['exit_code']==0
        ini=(folder/'omnetpp.ini').read_text()
        assert sha(folder/'omnetpp.ini')==native[f"results/raw/{case['id']}/omnetpp.ini"]
        assert f"seed-set = {case['seed']}" in ini
        assert f"*.useNr = {str(case['rat']=='NR').lower()}" in ini and '*.ue[*].app[*].reliable = false' in ini
        assert re.search(r'actualSimulationEndSeconds\s+12\s*$',(folder/'run.sca').read_text(),re.M)
        group=by_profile[case['phase'],case['policy']]
        sources={}
        tx,rx={},{}
        for path in sorted(folder.glob('events_*.csv')):
            for line_number,row in enumerate(ledger(path),2):
                if row['kind'] not in ['TXDATA','RXDATA']:
                    continue
                key=packet_key(row)
                packet=group[key]
                assert packet['bytes']==int(row['useful_bytes']) and int(row['app_bytes'])==packet['bytes']+40
                assert Decimal(row['time_s'])<=12
                info=(row,path.name,line_number)
                if row['kind']=='TXDATA':
                    assert key not in tx and path.name==f'events_MatchedCell_ue_{key[0]}__app_{key[1]}_.csv'
                    assert row['tx_s']==row['time_s'] and int(row['attempt'])==1
                    release_ps=round(packet['release_s']*10**12)
                    assert Decimal(row['release_s'])*10**12==release_ps and Decimal(row['release_s'])<=Decimal(row['tx_s']),(path,line_number,key,row['release_s'],packet['release_s'],row['tx_s'])
                    tx[key]=info
                else:
                    assert key not in rx and path.name==f'events_MatchedCell_server_app_{key[1]}_.csv'
                    rx[key]=info
        assert set(tx)==set(rx)==set(group), (case['id'],len(tx),len(rx),len(group))
        expected_traces=defaultdict(set)
        for key,packet in group.items():
            unit=units[packet['unit_id']]
            release=round(packet['release_s']*10**12)
            expected_traces[key[:2]].add((release,key[2],unit['bytes'] if key[1] else packet['bytes']))
            rx_row,rx_path,rx_line=rx[key]
            tx_row,tx_path,tx_line=tx[key]
            assert Decimal(rx_row['tx_s'])==Decimal(tx_row['tx_s'])<=Decimal(rx_row['time_s'])
            sources.setdefault(unit['ue'],unit['chunk_id'])
            assert sources[unit['ue']]==unit['chunk_id']
            all_scheduled.append(dict(case_id=case['id'],key=list(key),unit_id=unit['unit_id'],
                                      rx_s=rx_row['time_s'],tx_s=tx_row['time_s'],tx_path=tx_path,tx_line=tx_line,
                                      rx_path=rx_path,rx_line=rx_line,body_offset=packet['body_offset'],
                                      bytes=packet['bytes'],sha256=packet['packet_payload_sha256']))
        trace_bindings=re.findall(r'\*\.ue\[(\d+)\]\.app\[(\d+)\]\.traceFile = "\.\./\.\./\.\./(inputs/[^"]+)"',ini)
        assert len(trace_bindings)==10
        trace_sha={}
        for ue,flow,name in trace_bindings:
            triples=[tuple(map(int,x.split())) for x in (NATIVE/name).read_text().splitlines()]
            assert set(triples)==expected_traces[int(ue),int(flow)] and len(triples)==len(set(triples))
            trace_sha[f'{ue}:{flow}']=sha(NATIVE/name)
        latest=[max(Decimal(info[0]['time_s']) for info in rx.values())]
        timestamps=Counter(info[0]['time_s'] for info in rx.values())
        audited_cases.append(dict(**case,folder=a['folder'],sources=sources,tx_packets=len(tx),rx_packets=len(rx),
                                  max_rx_s=str(max(latest)),exact_rx_ties=sum(n-1 for n in timestamps.values()),
                                  trace_shas=trace_sha))
        print('AUDIT',case['id'],len(tx),flush=True)
    paired=defaultdict(list)
    for case in audited_cases:
        paired[(case['phase'],case['seed'],case['policy'])].append(case)
    assert all(len(pair)==2 and pair[0]['trace_shas']==pair[1]['trace_shas'] and
               pair[0]['sources']==pair[1]['sources'] for pair in paired.values())
    csvwrite(R/'results/PACKET_TO_UNIT_AUDIT.csv',audited_units)
    save(R/'results/AUDITED_UNITS.json',units,compact=True)
    save(R/'results/AUDITED_PACKET_EVENTS.json',all_scheduled,compact=True)
    save(R/'results/MAPPING_AUDIT.json',dict(status='PASS',cases=audited_cases,groups=len(paired),units=len(units),
                                            packet_events=len(all_scheduled),staged_files=len(copied)))

if __name__=='__main__':
    try:
        validate()
    except Exception:
        import traceback
        save(R/'results/MAPPING_AUDIT.json',dict(status='BLOCKED',traceback=traceback.format_exc()))
        raise
