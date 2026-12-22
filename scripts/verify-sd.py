#!/usr/bin/env python3
"""Read-only checks of image layout, FAT payload, raw boot images and ext4."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
from image_common import FAT_START, ROOT_START, MIB, regular, sha_file, region_sha, rkcrc

ROOT = Path(__file__).resolve().parents[1]

def require(condition):
    if not condition:
        raise ValueError('Image structure validation failed')

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--manifest', type=Path, required=True)
p.add_argument('--image', type=Path)
p.add_argument('--bootloader', type=Path, default=ROOT/'cache/bootloader')
a = p.parse_args()
m = json.loads(a.manifest.read_text())
image = regular(a.image or a.manifest.resolve().parent / m['image'])
if image.stat().st_size != m['image_bytes'] or sha_file(image) != m['image_sha256']:
    raise SystemExit('Whole-image size or SHA-256 mismatch')
with image.open('rb') as f:
    header = f.read(512)
    require(header[510:512] == b'\x55\xaa')
    disk_id = struct.unpack_from('<I', header, 440)[0]
    require(m['root_partuuid'] == f'{disk_id:08x}-02')
    for index, partition in enumerate(m['partitions']):
        entry = struct.unpack_from('<B3sB3sII', header, 446 + index * 16)
        require(entry[2] == (0x0c if index == 0 else 0x83))
        require(entry[4] * 512 == partition['offset_bytes'])
        require(entry[5] * 512 == partition['bytes'])
    require(m['partitions'][0]['offset_bytes'] == FAT_START)
    require(FAT_START + m['partitions'][0]['bytes'] == ROOT_START)
    require(ROOT_START + m['partitions'][1]['bytes'] == m['image_bytes'])
    f.seek(ROOT_START + 1024)
    superblock = f.read(1024)
    require(superblock[56:58] == b'\x53\xef')
    import uuid
    require(str(uuid.UUID(bytes=superblock[104:120])) == m['root_filesystem_uuid'])
    require(region_sha(f, ROOT_START, m['partitions'][1]['bytes']) == m['partitions'][1]['sha256'])
    for region in m['raw_regions']:
        require(region['offset_bytes'] + region['bytes'] <= FAT_START)
        require(region_sha(f, region['offset_bytes'], region['bytes']) == region['sha256'])
    if m['boot_route'] == 'dual':
        copies = []
        for n in range(4):
            f.seek((4+n)*MIB)
            parm = f.read(8)
            require(parm[:4] == b'PARM')
            length = struct.unpack_from('<I', parm, 4)[0]
            text = f.read(length)
            require(length < 4096 and m['root_partuuid'].encode() in text)
            stored = struct.unpack('<I', f.read(4))[0]
            require(stored == rkcrc(text, a.bootloader / 'rkcrc.h'))
            copies.append(text)
        require(len(set(copies)) == 1)
        for offset in (48,80,112):
            f.seek(offset*MIB)
            boot_header = f.read(16384)
            require(boot_header[:8] == b'ANDROID!')
            ks, _, rs, _, ss, _, _, page, _, _ = struct.unpack_from('<10I', boot_header, 8)
            require(page == 16384 and rs%4 == 0 and ss == 0)
            require(page + ((ks+page-1)//page)*page + ((rs+page-1)//page)*page <= 32*MIB)
# mtools independently parses the generated FAT; no mount or loop device.
for entry in m['payload']:
    command = ['mtype', '-i', str(image)+'@@'+str(FAT_START), '::/'+entry['file']]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        h = hashlib.sha256()
        size = 0
        while block := child.stdout.read(MIB):
            h.update(block); size += len(block)
        stderr = child.stderr.read().decode(errors='replace')
        if child.wait() or size != entry['bytes'] or h.hexdigest() != entry['sha256']:
            raise SystemExit('FAT payload mismatch: '+entry['file']+' '+stderr)
result = dict(image_sha256=m['image_sha256'], layout_and_filesystems_valid=True,
              fat_payload_verified=len(m['payload']), root_partition_hash_valid=True,
              legacy_boot_format_checked=m['boot_route']=='dual',
              board_hardware_tested=False, emmc_disabled=m['emmc_disabled'])
Path(str(a.manifest)+'.validation.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
