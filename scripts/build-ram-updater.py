#!/usr/bin/env python3
"""Build a RAM-only SD maintenance boot file from matching Debian modules.

Only regular files are opened. The original boot payload is embedded to allow
UART-only rollback before an SD image has been overwritten.
"""
import argparse
import gzip
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cpio(root):
    result = bytearray()
    inode = 1
    def add(name, mode, data=b'', major=0, minor=0):
        nonlocal inode
        name = name.encode() + b'\0'
        values = [inode, mode, 0, 0, 1, 0, len(data), 0, 0, major, minor, len(name), 0]
        inode += 1
        result.extend(b'070701' + b''.join(f'{v:08x}'.encode() for v in values))
        result.extend(name); result.extend(bytes(-len(result) % 4))
        result.extend(data); result.extend(bytes(-len(result) % 4))
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            add(name, stat.S_IFLNK | 0o777, os.readlink(path).encode())
        elif path.is_dir():
            add(name, stat.S_IFDIR | 0o755)
        else:
            add(name, stat.S_IFREG | (path.stat().st_mode & 0o777), path.read_bytes())
    for name, major, minor in [('console', 5, 1), ('null', 1, 3), ('zero', 1, 5), ('tty', 5, 0)]:
        add('dev/' + name, stat.S_IFCHR | 0o600, major=major, minor=minor)
    add('TRAILER!!!', 0)
    result.extend(bytes(-len(result) % 512))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rootfs', type=Path, default=ROOT / 'build/rootfs-audio.tar')
    p.add_argument('--busybox', type=Path, required=True)
    p.add_argument('--zstd', type=Path, required=True)
    p.add_argument('--original-boot', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    for item in (a.rootfs, a.busybox, a.zstd, a.original_boot):
        if not item.is_file():
            p.error('Expected a regular input file: ' + str(item))
    bbconfig = a.busybox.with_name('.config')
    config = bbconfig.read_text()
    for setting in ['CONFIG_STATIC=y', 'CONFIG_MODPROBE=y',
                    'CONFIG_DEFAULT_MODULES_DIR="/lib/modules"',
                    'CONFIG_DEFAULT_DEPMOD_FILE="modules.dep"']:
        if setting not in config.splitlines():
            raise ValueError('BusyBox config must contain ' + setting)
    out = a.output.resolve()
    if out.exists():
        raise ValueError('Refusing to overwrite ' + str(out))
    out.mkdir(parents=True)
    stage = out / 'rootfs'
    shutil.copytree(ROOT / 'ram-updater/rootfs', stage)
    for folder in ['bin', 'sbin', 'lib', 'dev', 'proc', 'sys', 'run', 'tmp', 'root', 'opt']:
        (stage / folder).mkdir(exist_ok=True)
    for f in stage.rglob('*'):
        if f.is_file():
            f.chmod(0o755)
    shutil.copy2(a.busybox, stage / 'bin/busybox')
    applets = subprocess.check_output([str(a.busybox.resolve()), '--list'], text=True).splitlines()
    for required in ['modprobe', 'insmod', 'sha256sum', 'wget', 'dd', 'stat', 'blockdev']:
        if required not in applets:
            raise ValueError('Missing BusyBox applet ' + required)
    for name in applets:
        (stage / 'bin' / name).symlink_to('busybox')
    shutil.copy2(a.zstd, stage / 'bin/zstd')
    metadata = json.loads(Path(str(a.rootfs) + '.json').read_text())
    with a.rootfs.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != metadata['sha256']:
            raise ValueError('Rootfs hash mismatch')
    release = metadata['kernel_release']
    base = 'usr/lib/modules/' + release + '/'
    with tarfile.open(a.rootfs) as archive:
        members = {m.name.removeprefix('./'): m for m in archive}
        def read(name):
            member = members[name]
            if not member.isfile():
                raise ValueError('Expected regular archive member ' + name)
            return archive.extractfile(member).read()
        (out / 'zImage').write_bytes(read('boot/vmlinuz-' + release))
        deps = {}
        for line in read(base + 'modules.dep').decode().splitlines():
            key, values = line.split(':', 1)
            deps[key] = values.split()
        names = {Path(k).name.split('.ko')[0].replace('-', '_'): k for k in deps}
        builtins = {Path(k).name.split('.ko')[0].replace('-', '_')
                    for k in read(base + 'modules.builtin').decode().splitlines()}
        wanted = ['i2c_rk3x', 'rk808_regulator', 'clk_rk808', 'fixed', 'dw_mmc_rockchip', 'realtek', 'dwmac_rk']
        selected = set()
        def include(key):
            if key in selected:
                return
            selected.add(key)
            for dep in deps[key]:
                include(dep)
        for name in wanted:
            if name in names:
                include(names[name])
            elif name not in builtins:
                raise ValueError('Missing required driver ' + name)
        modules = stage / 'lib/modules' / release
        for name in sorted(selected):
            data = read(base + name)
            if name.endswith('.xz'):
                data = lzma.decompress(data)
            target = modules / name.removesuffix('.xz')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for name in ['modules.builtin', 'modules.builtin.modinfo', 'modules.order']:
            (modules / name).write_bytes(read(base + name))
    subprocess.run(['depmod', '-b', str(stage), release], check=True)
    old = a.original_boot.read_bytes()
    if len(old) != 32 * MIB or old[:8] != b'ANDROID!':
        raise ValueError('Original boot payload must be a padded 32 MiB Android boot file')
    subprocess.run(['zstd', '-q', '-3', str(a.original_boot), '-o', str(stage / 'opt/original-boot.img.zst')], check=True)
    (stage / 'etc/original-boot.sha256').write_text(digest(old) + '\n')
    (stage / 'etc/kernel-release').write_text(release + '\n')
    raw = cpio(stage)
    (out / 'initramfs.cpio').write_bytes(raw)
    ramdisk = gzip.compress(raw, compresslevel=6, mtime=0)
    ramdisk += bytes(-len(ramdisk) % 4)
    (out / 'initrd.img').write_bytes(ramdisk)
    tool = out / 'mkbootimg'
    bootdir = ROOT / 'cache/bootloader'
    subprocess.run(['gcc', '-O2', '-Wno-deprecated-declarations', '-o', str(tool), str(bootdir/'mkbootimg.c'), '-I', str(bootdir), '-lcrypto'], check=True)
    boot = out / 'ram-updater-boot.img'
    subprocess.run([str(tool), '--kernel', str(out/'zImage'), '--ramdisk', str(out/'initrd.img'), '--pagesize', '16384', '--kernel_offset', '0x60408000', '--ramdisk_offset', '0x62000000', '--second_offset', '0x60f00000', '--tags_offset', '0x60088000', '--board', 'rk3288-ram', '-o', str(boot)], check=True)
    if boot.stat().st_size > 32 * MIB:
        raise ValueError('Maintenance boot exceeds vendor slot size')
    with boot.open('r+b') as stream:
        stream.truncate(32 * MIB)
    result = dict(kernel_release=release, rootfs_source_sha256=metadata['sha256'],
                  boot_file=boot.name, boot_bytes=boot.stat().st_size, boot_sha256=digest(boot.read_bytes()),
                  original_boot_sha256=digest(old), initramfs_bytes=len(raw), ramdisk_bytes=len(ramdisk),
                  module_files=sorted(selected), busybox_sha256=digest(a.busybox.read_bytes()),
                  busybox_config_sha256=digest(bbconfig.read_bytes()),
                  zstd_sha256=digest(a.zstd.read_bytes()), root='RAM initramfs',
                  automatic_sd_writes=False, sd_filesystems_mounted=False, embedded_offline_boot_rollback=True)
    (out/'BUILD.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
