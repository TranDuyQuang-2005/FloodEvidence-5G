'use strict';
/* Scoped display protocol, exact-slot masks and measurement hooks. */
const keys = ['new720', 'new1080'];
const playoutLag = 650, slotMs = 40;
let t0 = null, paused = false;
const streams = {};
let samples = {}, latest = {}, flags = {}, errors = [];

const freshTrack = () => ({
    frames: [], last: null, rx: new Map(), masks: new Map(), draws: [], slot: -1, shown: -1,
    displayMask: false, showMask: true, latestIndex: null, cursor: -1, complete: false,
    counts: { enqueued: 0, decoded: 0, drawn: 0, painted: 0, overlay_exact: 0, overlay_stale: 0 }
});
function resetPlayer() {
    t0 = null;
    paused = false;
    errors = [];
    for (const key of keys) {
        const card = streams[key].card;
        for (const { frame } of streams[key].frames || []) frame.close();
        for (const bitmap of streams[key].masks?.values() || []) bitmap.close();
        const canvas = card.querySelector('canvas');
        const ctx = canvas.getContext('2d', { alpha: false });
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        const water = card.querySelector(".water").getContext("2d");
        water.clearRect(0, 0, canvas.width, canvas.height);
        streams[key] = { ...freshTrack(), card, ctx, water };
        samples[key] = []; latest[key] = []; flags[key] = [];
    }
}
window.measurement = () => ({ samples, errors, latest, flags, start: t0, playout_lag_ms: playoutLag,
    tracks: Object.fromEntries(keys.map(key => [key, { ...streams[key].counts }])) });

function codec(data) {
    for (let i = 0; i < data.length - 7; i++) {
        if (!data[i] && !data[i+1] && !data[i+2] && data[i+3] === 1 && (data[i+4] & 31) === 7)
            return 'avc1.' + [data[i+5],data[i+6],data[i+7]].map(n => n.toString(16).padStart(2,'0')).join('');
    }
    throw Error('missing SPS');
}
async function openStream(key) {
    const track = streams[key];
    let decoder = null;
    try {
        const response = await fetch('/play?source=' + key);
        if (!response.ok) throw Error('HTTP ' + response.status);
        const reader = response.body.getReader();
        let buffer = new Uint8Array();
        while (true) {
            const packet = await reader.read();
            if (packet.done) break;
            if (buffer.length) {
                const joined = new Uint8Array(buffer.length + packet.value.length);
                joined.set(buffer); joined.set(packet.value, buffer.length); buffer = joined;
            } else buffer = packet.value;
            let offset = 0;
            while (buffer.length - offset >= 12) {
                const header = new DataView(buffer.buffer, buffer.byteOffset + offset);
                const index = header.getUint32(0), length = header.getUint32(4), idr = header.getUint32(8);
                if (buffer.length - offset < 12 + length) break;
                const data = buffer.subarray(offset + 12, offset + 12 + length);
                offset += 12 + length;
                if (!length) continue;
                if (!decoder) {
                    decoder = new VideoDecoder({
                        output: frame => { track.counts.decoded++; track.frames.push({
                            index: frame.timestamp / 40000, frame, decoded: performance.now()
                        }); },
                        error: failure => errors.push(key + ' decoder ' + String(failure))
                    });
                    decoder.configure({ codec: codec(data), optimizeForLatency: true,
                        hardwareAcceleration: 'prefer-software' });
                }
                track.rx.set(index, performance.now()); track.counts.enqueued++;
                decoder.decode(new EncodedVideoChunk({ type: idr ? 'key' : 'delta',
                    timestamp: index * 40000, duration: 40000, data }));
            }
            buffer = buffer.slice(offset);
        }
        if (decoder?.state === 'configured') await decoder.flush();
        if (buffer.length) errors.push(key + ' incomplete HTTP frame');
    } catch (error) {
        errors.push(key + ' ' + String(error));
    } finally {
        if (decoder && decoder.state !== 'closed') decoder.close();
        track.complete = true;
    }
}
const columnsByWidth = new Map();
async function makeOverlay(track, index, packed) {
    try {
        const compressed = Uint8Array.from(atob(packed.data), c => c.charCodeAt(0));
        const bytes = await new Response(new Blob([compressed]).stream()
            .pipeThrough(new DecompressionStream('deflate'))).arrayBuffer();
        const raw = new Uint8Array(bytes);
        if (raw.length !== Math.ceil(packed.w * packed.h / 8)) throw Error('mask geometry');
        const width = 640, height = 360, image = new ImageData(width, height);
        if (!columnsByWidth.has(packed.w)) {
            if (columnsByWidth.size >= 4) columnsByWidth.clear();
            columnsByWidth.set(packed.w, Uint16Array.from({length:width},(_,x)=>Math.floor(x*packed.w/width)));
        }
        const columns = columnsByWidth.get(packed.w);
        for (let y = 0; y < height; y++) {
            const row = Math.floor(y * packed.h / height) * packed.w;
            for (let x = 0; x < width; x++) {
                const src = row + columns[x];
                if (!(raw[src >> 3] & (128 >> (src & 7)))) continue;
                const offset = (y * width + x) * 4;
                image.data[offset] = 43; image.data[offset+1] = 229;
                image.data[offset+2] = 185; image.data[offset+3] = 255;
            }
        }
        const bitmap = await createImageBitmap(image);
        if (Object.values(streams).includes(track) && index > track.slot) track.masks.set(index, bitmap);
        else bitmap.close();
    } catch (error) {
        errors.push('mask ' + index + ' ' + String(error));
    }
}
function playout(now) {
    for (const key of keys) {
        const track = streams[key];
        if (!track?.ctx) continue;
        if (track.last) {
            track.last.paint_ms = now;
            samples[key].push(track.last);
            track.last = null;
            track.counts.painted++;
        }
        const next = track.frames[0];
        if (t0 === null || !next || now < t0 + playoutLag + next.index * slotMs) continue;
        track.frames.shift();
        const { index, frame, decoded } = next;
        track.slot = index;
        if (paused) { frame.close(); continue; }
        const { ctx, water } = track;
        ctx.drawImage(frame, 0, 0, ctx.canvas.width, ctx.canvas.height);
        frame.close();
        track.counts.drawn++;
        track.draws.push(now);
        while (track.draws[0] < now - 1000) track.draws.shift();
        const mask = track.masks.get(index);
        const displayed = track.showMask && !!mask;
        if (track.displayMask) water.clearRect(0, 0, ctx.canvas.width, ctx.canvas.height);
        if (displayed) {
            water.drawImage(mask, 0, 0, ctx.canvas.width, ctx.canvas.height);
            track.counts.overlay_exact++;
        }
        track.shown = index;
        track.displayMask = displayed;
        track.last = { slot: index, rx_ms: track.rx.get(index), decode_ms: decoded, draw_ms: now,
            overlay_slot: displayed ? index : null, overlay_age_ms: displayed ? now - t0 - index * slotMs : null };
    }
    requestAnimationFrame(playout);
}
requestAnimationFrame(playout);
