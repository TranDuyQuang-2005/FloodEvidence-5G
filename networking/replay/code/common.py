from pathlib import Path
import csv
import hashlib
import json
import datetime
import os
import sys

sys.dont_write_bytecode = True
R = Path(__file__).resolve().parents[1]
OLD = Path(os.environ.get("FLOODEVIDENCE_ARCHIVE_ROOT", R.parent)).expanduser().resolve()
NATIVE = R / 'input/mvp05'
CHECKPOINT = '0a01bfd427fd10fdbabc59c9abb35cf987b420cccccf73e045ea25e4f119b05a'
WIDTH, HEIGHT = 1280, 720

def sha(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            result.update(block)
    return result.hexdigest()

def dig(raw):
    return hashlib.sha256(raw).hexdigest()

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def save(path, value, compact=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=None if compact else 2), encoding='utf-8')

def csvwrite(path, rows):
    names = list(dict.fromkeys(key for row in rows for key in row))
    with Path(path).open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)

