"""Regular-file image helpers; no block device access in this module."""
import hashlib
import os
import re
import stat
import struct
import subprocess
from pathlib import Path

MIB = 1024 * 1024
SECTOR = 512
FAT_START = 192 * MIB
ROOT_START = 512 * MIB


def sha_file(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def regular(path):
    path = Path(path).resolve(strict=True)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError('Expected a regular file: ' + str(path))
    return path


def run(*args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, **kwargs)


def rkcrc(data, header):
    source = Path(header).read_text()
    values = re.search(r'crc32table\[\]\s*=\s*\{(.*?)\};', source, re.S)[1]
    table = [int(x, 16) for x in values.split(',') if x.strip()]
    if len(table) != 256:
        raise ValueError('Bad published CRC table')
    result = 0
    for byte in data:
        result = ((result << 8) & 0xffffffff) ^ table[(result >> 24) ^ byte]
    return result


def legacy_blob(tag, data, crc_header):
    return tag + struct.pack('<I', len(data)) + data + struct.pack('<I', rkcrc(data, crc_header))


def make_mbr(size, disk_id):
    if size <= ROOT_START or size % MIB or size // SECTOR > 0xffffffff:
        raise ValueError('Image size must fit an MBR and contain both partitions')
    mbr = bytearray(SECTOR)
    struct.pack_into('<I', mbr, 440, disk_id)
    for i, (start, length, typecode) in enumerate([
        (FAT_START, ROOT_START - FAT_START, 0x0c),
        (ROOT_START, size - ROOT_START, 0x83),
    ]):
        struct.pack_into('<B3sB3sII', mbr, 446 + i * 16, 0x80 if i == 0 else 0,
                         b'\xfe\xff\xff', typecode, b'\xfe\xff\xff', start // SECTOR, length // SECTOR)
    mbr[510:512] = b'\x55\xaa'
    return bytes(mbr)


def sparse_copy(source, target, offset=0):
    """Copy only allocated extents; preallocated target is sparse/zero-filled."""
    with Path(source).open('rb') as src, Path(target).open('r+b') as dst:
        length = os.fstat(src.fileno()).st_size
        position = 0
        while position < length:
            try:
                start = os.lseek(src.fileno(), position, os.SEEK_DATA)
            except OSError as error:
                if error.errno == 6:  # ENXIO: no more allocated data
                    break
                if error.errno not in (22, 95):
                    raise
                start = position
                end = length
            else:
                end = min(os.lseek(src.fileno(), start, os.SEEK_HOLE), length)
            src.seek(start)
            dst.seek(offset + start)
            remaining = end - start
            while remaining:
                chunk = src.read(min(4 * MIB, remaining))
                if not chunk:
                    raise OSError('Short sparse source read')
                dst.write(chunk)
                remaining -= len(chunk)
            position = end


def region_sha(stream, offset, length):
    stream.seek(offset)
    h = hashlib.sha256()
    while length:
        data = stream.read(min(4 * MIB, length))
        if not data:
            raise OSError('Short image region')
        h.update(data)
        length -= len(data)
    return h.hexdigest()
