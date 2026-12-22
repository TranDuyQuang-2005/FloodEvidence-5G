"""Paced H.264 replay, real loopback transport, independent decode and AI workers."""
from common import *
from model_runtime import Model, clock
from collections import deque
import io
import queue
import socket
import struct
import subprocess
import threading
import time
import numpy as np
from PIL import Image

PROTOCOL = read(R/'configs/LOCKED_PROTOCOL.json')
SOURCES = {x['source']: x for x in read(R/'configs/SOURCES.json')}
FRAME_BYTES = WIDTH * HEIGHT * 3
HEADER = struct.Struct('!II32s')
VIDEO_DECODER = ['ffmpeg', '-v', 'error', '-probesize', '32', '-analyzeduration', '0',
                 '-flags', 'low_delay', '-threads', '1', '-f', 'h264', '-i', 'pipe:0',
                 '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', 'pipe:1']

def exact(reader, count):
    data = bytearray()
    while len(data) < count:
        part = reader(count - len(data))
        if not part:
            break
        data.extend(part)
    return bytes(data)

def pause_until(at):
    remaining = at - clock()
    if remaining > 0:
        time.sleep(remaining)

def serialize(row, mask, folder, now, metadata):
    row['serialize_start_s'] = now()
    target = folder / 'masks' / row['source'] / f"{row['frame']:05}.png"
    stream = io.BytesIO()
    Image.fromarray(mask.astype(np.uint8) * 255).save(stream, format='PNG', compress_level=9)
    png = stream.getvalue()
    row['png_end_s'] = now()
    row['mask_sha256'] = hashlib.sha256(png).hexdigest()
    row['mask_path'] = target.relative_to(R).as_posix()
    row['disk_begin_s'] = now()
    target.write_bytes(png)
    row['disk_end_s'] = now()
    assert metadata == (row['source'], row['frame'], row['rgb_sha256'], CHECKPOINT)
    row['pair_identity_verified'] = True
    row['outcome'] = 'ready'
    row['evidence_ready_s'] = now()

class InferenceQueue:
    def __init__(self, policy, sources, now, events):
        self.policy = policy
        family = 'R5' if policy.startswith('R5_') else policy
        self.limit = PROTOCOL['queue_limits'].get(family, 8)
        self.cond = threading.Condition()
        self.items = deque()
        self.sources = sources
        self.now = now
        self.events = events
        self.workers_open = len(sources)
        self.latest_valid = {}
        self.round_robin = 0
        self.service = .06

    def event(self, what, row=None):
        self.events.append(dict(t=self.now(), queue='inference', event=what,
                                source=row['source'] if row else None,
                                frame=row['frame'] if row else None, occupancy=len(self.items)))

    def offer(self, row, raw):
        with self.cond:
            if self.policy.startswith('R5_'):
                rate = float(self.policy.partition('_')[2])
                frame = row['frame']
                if frame and int(frame*rate/25) == int((frame-1)*rate/25):
                    row['outcome'] = 'fixed_rate_not_selected'
                    self.event(row['outcome'], row)
                    return
            if self.policy == 'R2':
                if not self.cond.wait_for(lambda: len(self.items) < self.limit, timeout=45):
                    raise RuntimeError('FIFO backpressure timeout')
            elif self.policy == 'R4':
                for previous, _ in self.items:
                    previous['outcome'] = 'superseded'
                    self.event('superseded', previous)
                self.items.clear()
            elif len(self.items) >= self.limit:
                row['outcome'] = 'queue_full'
                self.event('queue_full', row)
                return
            row['inference_enqueued_s'] = self.now()
            self.items.append((row, raw))
            self.event('push', row)
            self.cond.notify_all()

    def take(self):
        with self.cond:
            while True:
                if not self.cond.wait_for(lambda: self.items or not self.workers_open, timeout=45):
                    raise RuntimeError('inference pipeline timeout')
                if not self.items:
                    return None
                if self.policy == 'R7':
                    for step in range(len(self.sources)):
                        idx = (self.round_robin+step) % len(self.sources)
                        candidate = next((x for x in self.items if x[0]['source']==self.sources[idx]), None)
                        if candidate:
                            self.round_robin = (idx+1) % len(self.sources)
                            break
                elif self.policy == 'R8':
                    candidate = max(self.items, key=lambda x: (
                        self.now()-self.latest_valid.get(x[0]['source'], -1),
                        x[0]['capture_s']))
                elif self.policy == 'R6':
                    candidate = min(self.items, key=lambda x: x[0]['capture_s'])
                else:
                    candidate = self.items[0]
                self.items.remove(candidate)
                row = candidate[0]
                self.event('pop', row)
                self.cond.notify_all()
                if self.policy == 'R6' and self.now()+self.service > row['capture_s']+1:
                    row['outcome'] = 'predicted_deadline_miss'
                    self.event(row['outcome'], row)
                else:
                    return candidate

    def finish_source(self):
        with self.cond:
            self.workers_open -= 1
            self.cond.notify_all()

def raw_source(source):
    result = subprocess.run(['ffmpeg','-v','error','-threads','1','-i',str(R/'data'/source/'source.mp4'),
                             '-an','-threads','1','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],
                            check=True, capture_output=True)
    assert len(result.stdout) == SOURCES[source]['frames']*FRAME_BYTES
    return result.stdout

def corrected(policy, sources, folder, model, cached):
    start = clock()
    epoch = start + .65
    now = lambda: clock()-start
    rows = {s: [dict(source=s, frame=i, pts_s=pts, capture_s=.65+pts, outcome='pending')
                for i, pts in enumerate(SOURCES[s]['pts'])] for s in sources}
    events = []
    requests = InferenceQueue(policy, sources, now, events)
    masks = queue.Queue(maxsize=4)
    display = queue.Queue(maxsize=8)
    errors, threads, processes, commands = [], [], [], []
    counters = {source:dict(encoded_bytes=0, app_bytes=0) for source in sources}
    children_logs = []

    def spawn(name, task, *args):
        def run():
            try:
                task(*args)
            except BaseException:
                import traceback
                errors.append(dict(worker=name, traceback=traceback.format_exc()))
        worker = threading.Thread(target=run, name=name, daemon=True)
        worker.start()
        threads.append(worker)
        return worker

    def log_queue(name, event, q, row):
        events.append(dict(t=now(), queue=name, event=event, occupancy=q.qsize(),
                           source=row['source'], frame=row['frame']))

    def render():
        done = 0
        while done < len(sources):
            item = display.get(timeout=40)
            if item is None:
                done += 1
                continue
            row = item
            log_queue('display', 'pop', display, row)
            # Logical display sink commits decoded RGB identity; physical scan-out separate.
            row['display_s'] = now()

    def infer():
        while (item := requests.take()) is not None:
            row, raw = item
            row['inference_start_s'] = now()
            prediction, times = model.predict(np.frombuffer(raw, np.uint8).reshape(HEIGHT,WIDTH,3))
            row.update(times)
            row['inference_end_s'] = now()
            row['serializer_enqueued_s'] = now()
            masks.put((row, prediction, (row['source'],row['frame'],row['rgb_sha256'],CHECKPOINT)), timeout=40)
            log_queue('serialization','push',masks,row)
        masks.put(None, timeout=40)

    def save_masks():
        while (item := masks.get(timeout=40)) is not None:
            row, prediction, meta = item
            log_queue('serialization','pop',masks,row)
            serialize(row, prediction, folder, now, meta)
            with requests.cond:
                source = row['source']
                if row['evidence_ready_s']-row['capture_s'] <= 1:
                    requests.latest_valid[source] = max(requests.latest_valid.get(source, -1), row['capture_s'])
                observed = row['inference_wall_s'] + row['disk_end_s'] - row['serialize_start_s']
                requests.service = .8*requests.service + .2*observed

    spawn('display', render)
    spawn('inference', infer)
    spawn('serialization', save_masks)
    for source in sources:
        (folder/'masks'/source).mkdir(parents=True, exist_ok=True)
        sdir = folder/'access_units'/source
        sdir.mkdir(parents=True)
        stages = [
            ['ffmpeg','-y','-v','error','-f','rawvideo','-pixel_format','rgb24','-video_size','1280x720',
             '-framerate','25','-i','pipe:0','-an','-c:v','libx264','-preset','veryfast','-crf','18',
             '-threads','2','-tune','zerolatency','-g','25','-keyint_min','25','-sc_threshold','0','-bf','0',
             '-x264-params','aud=1:repeat-headers=1','-f','image2','-atomic_writing','1','-start_number','0',
             str(sdir/'%05d.h264')],
            VIDEO_DECODER
        ]
        encoder_log = (folder/f'{source}_encoder.log').open('wb')
        decoder_log = (folder/f'{source}_decoder.log').open('wb')
        children_logs.extend([encoder_log,decoder_log])
        encoder = subprocess.Popen(stages[0], stdin=subprocess.PIPE, stderr=encoder_log)
        decoder = subprocess.Popen(stages[1], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=decoder_log)
        processes.extend([encoder, decoder])
        commands.extend(stages)
        listener = socket.socket()
        listener.bind(('127.0.0.1',0))
        listener.listen()
        tx = socket.create_connection(listener.getsockname(), timeout=35)
        rx,_ = listener.accept()
        listener.close()
        rx.settimeout(35)
        tx.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        input_queue = queue.Queue(maxsize=8)
        group = rows[source]

        def capture(group, rgb, encoder):
            with encoder.stdin:
                for row in group:
                    pause_until(start+row['capture_s'])
                    row['capture_observed_s'] = now()
                    offset = row['frame']*FRAME_BYTES
                    row['encode_submit_s'] = now()
                    encoder.stdin.write(rgb[offset:offset+FRAME_BYTES])
                    encoder.stdin.flush()
                    row['encode_input_end_s'] = now()

        def publish(group, tx, directory, counter):
            with tx:
                for row in group:
                    path = directory/f"{row['frame']:05}.h264"
                    deadline = clock()+35
                    while not path.is_file():
                        if clock() > deadline:
                            raise TimeoutError(str(path))
                        time.sleep(.001)
                    row['encode_ready_observed_s'] = now()
                    row['encode_disk_read_start_s'] = now()
                    read_deadline = clock()+2
                    retries = 0
                    while True:
                        try:
                            body = path.read_bytes()
                            break
                        except (PermissionError, FileNotFoundError):
                            if clock()>=read_deadline:
                                raise
                            retries += 1
                            time.sleep(.004)
                    row['encode_disk_open_retries'] = retries
                    row['encode_disk_read_end_s'] = now()
                    assert body.startswith((b'\x00\x00\x01',b'\x00\x00\x00\x01'))
                    digest = hashlib.sha256(body).digest()
                    row['access_unit_sha256'] = digest.hex()
                    row['access_unit_bytes'] = len(body)
                    row['tx_start_s'] = now()
                    tx.sendall(HEADER.pack(row['frame'],len(body),digest)+body)
                    row['tx_end_s'] = now()
                    counter['encoded_bytes'] += len(body)
                    counter['app_bytes'] += len(body)+HEADER.size

        def receive(group, rx, input_queue):
            with rx:
                for row in group:
                    header = exact(rx.recv, HEADER.size)
                    if len(header) != HEADER.size:
                        raise EOFError(f'Source {row["source"]}: missing AU header for frame {row["frame"]}')
                    frame, size, digest = HEADER.unpack(header)
                    assert frame==row['frame'] and 0<size<2000000
                    body = exact(rx.recv,size)
                    assert len(body)==size and hashlib.sha256(body).digest()==digest
                    row['rx_end_s'] = now()
                    input_queue.put((row,body),timeout=40)
                    log_queue('decoder_input','push',input_queue,row)
            input_queue.put(None,timeout=40)

        def feed(decoder, input_queue):
            with decoder.stdin:
                while (item := input_queue.get(timeout=40)) is not None:
                    row, body = item
                    log_queue('decoder_input','pop',input_queue,row)
                    row['decoder_feed_start_s'] = now()
                    decoder.stdin.write(body)
                    decoder.stdin.flush()
                    row['decoder_feed_end_s'] = now()

        def decode(group, decoder):
            try:
                for row in group:
                    row['decoder_read_start_s'] = now()
                    raw = exact(decoder.stdout.read, FRAME_BYTES)
                    row['decoded_s'] = now()
                    assert len(raw)==FRAME_BYTES
                    row['rgb_sha256'] = hashlib.sha256(raw).hexdigest()
                    display.put(row,timeout=40)
                    log_queue('display','push',display,row)
                    requests.offer(row, raw)
                assert not decoder.stdout.read(1), 'Unexpected extra frame'
            finally:
                display.put(None,timeout=40)
                requests.finish_source()

        spawn(f'{source}-capture', capture, group, cached[source], encoder)
        spawn(f'{source}-publish', publish, group, tx, sdir, counters[source])
        spawn(f'{source}-receive', receive, group, rx, input_queue)
        spawn(f'{source}-feed', feed, decoder, input_queue)
        spawn(f'{source}-decode', decode, group, decoder)

    timeout = clock()+55
    try:
        for thread in threads:
            while thread.is_alive() and clock()<timeout and not errors:
                thread.join(timeout=.15)
        save(folder/'COMMANDS.json', commands)
        save(folder/'ERRORS.json', errors)
        assert not errors, errors
        assert not any(t.is_alive() for t in threads), 'Pipeline worker timed out'
        assert all(p.wait(timeout=5)==0 for p in processes)
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
        for handle in children_logs:
            handle.close()
    return dict(rows=[x for group in rows.values() for x in group], queues=events, resources=counters,
                total_wall_s=now(), model=model.profile, clock='process monotonic seconds from run origin')
