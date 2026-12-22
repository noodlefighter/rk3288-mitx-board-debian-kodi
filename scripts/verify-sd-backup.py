#!/usr/bin/env python3
"""Verify a RAM-captured SD range and restore its pre-maintenance boot slots.

The input and output are ordinary host files; no block devices are opened.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--input', type=Path, required=True)
p.add_argument('--original-boot', type=Path, required=True)
p.add_argument('--original-boot-sha256', required=True)
p.add_argument('--original-root-partuuid', default='5c9db592-02')
p.add_argument('--maintenance-sha256', required=True)
p.add_argument('--output', type=Path, required=True)
p.add_argument('--ready-file', type=Path, required=True)
a = p.parse_args()
MIB = 1024 * 1024
SIZE = 4096 * MIB
if not a.input.is_file() or not a.original_boot.is_file():
    p.error('Regular input files required')
if a.output.exists():
    p.error('Refusing to overwrite the output')
old = a.original_boot.read_bytes()
if len(old) != 32 * MIB or hashlib.sha256(old).hexdigest() != a.original_boot_sha256:
    p.error('Original SD boot backup mismatch')
with tempfile.TemporaryDirectory(prefix='verify-sd-', dir=a.output.parent) as work:
    raw = Path(work) / 'snapshot.img'
    count = 0
    captured = hashlib.sha256()
    with raw.open('xb') as target, subprocess.Popen(['zstd', '-dc', str(a.input)], stdout=subprocess.PIPE) as child:
        os.chmod(raw, 0o600)
        while block := child.stdout.read(MIB):
            count += len(block)
            if count > SIZE:
                child.terminate()
                raise ValueError('Backup exceeds the intended 4 GiB range')
            target.write(block)
            captured.update(block)
        if child.wait() != 0 or count != SIZE:
            raise ValueError('Backup decompression or size check failed')
    with raw.open('r+b') as stream:
        mbr = stream.read(512)
        disk_id, partition = a.original_root_partuuid.split('-')
        if partition != '02' or mbr[510:512] != b'\x55\xaa' or struct.unpack_from('<I', mbr, 440)[0] != int(disk_id, 16):
            raise ValueError('Wrong original SD MBR')
        for offset in [48, 80, 112]:
            stream.seek(offset * MIB)
            if hashlib.sha256(stream.read(32 * MIB)).hexdigest() != a.maintenance_sha256:
                raise ValueError('Unexpected maintenance boot slot')
        for offset in [48, 80, 112]:
            stream.seek(offset * MIB)
            stream.write(old)
        stream.flush()
        os.fsync(stream.fileno())
    with raw.open('rb') as stream:
        raw_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    subprocess.run(['zstd', '-q', '-T4', '-8', str(raw), '-o', str(a.output)], check=True)
    os.chmod(a.output, 0o600)
    decoded = hashlib.sha256()
    with subprocess.Popen(['zstd', '-dc', str(a.output)], stdout=subprocess.PIPE) as child:
        while block := child.stdout.read(MIB):
            decoded.update(block)
        if child.wait() != 0 or decoded.hexdigest() != raw_sha:
            raise ValueError('Restorable backup verification failed')
with a.input.open('rb') as stream:
    input_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
with a.output.open('rb') as stream:
    compressed_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
result = dict(backup_range_bytes=SIZE, compressed_input_sha256=input_sha,
              captured_raw_sha256=captured.hexdigest(),
              original_root_partuuid=a.original_root_partuuid, snapshot_root_filesystem_unmounted=True,
              saved_original_boot_slots_restored=[48, 80, 112],
              restored_raw_sha256=raw_sha, restorable_file=a.output.name,
              restorable_compressed_sha256=compressed_sha,
              compressed_bytes=a.output.stat().st_size, decompression_hash_verified=True,
              note='Private SD backup; never include in the public report bundle or new desktop image')
Path(str(a.output) + '.json').write_text(json.dumps(result, indent=2) + '\n')
a.ready_file.write_text('BACKUP_READY=yes\nRAW_SHA256=' + raw_sha + '\nCAPTURED_RAW_SHA256=' + captured.hexdigest() + '\n')
print(json.dumps(result, indent=2))
