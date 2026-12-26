#!/usr/bin/env python3
"""Pack a clean armhf rootfs plus board DTB into a regular-file SD image."""
import argparse
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import stat
import struct
import subprocess
import tarfile
import tempfile
import uuid

import fix_iommu_oas
from image_common import FAT_START, ROOT_START, MIB, regular, run, sha_file, make_mbr, legacy_blob, sparse_copy

ROOT = Path(__file__).resolve().parents[1]


def archive_files(path):
    tar = tarfile.open(path, 'r:')
    members = {}
    for entry in tar:
        name = entry.name.removeprefix('./')
        if name.startswith('/') or '..' in Path(name).parts:
            tar.close()
            raise ValueError('Unsafe rootfs member: ' + entry.name)
        members[name] = entry
    return tar, members


def extract_boot(tar, members, dest):
    required = 'usr/share/rk3288-build/kernel-release'
    if required not in members:
        raise ValueError('Use the rootfs built by build-rootfs.sh (kernel metadata missing)')
    release = tar.extractfile(members[required]).read().decode().strip()
    if not ((release.startswith('6.12.') and release.endswith('-armmp')) or release == '7.3.4+deb13-armmp'):
        raise ValueError('Review kernel/DT compatibility: ' + release)
    module_dir = f'usr/lib/modules/{release}'
    for names, output in [((f'boot/vmlinuz-{release}', f'{module_dir}/vmlinuz'), 'zImage'),
                          ((f'boot/initrd.img-{release}',), 'initrd.img'),
                          ((f'boot/config-{release}', f'{module_dir}/config'), 'kernel.config')]:
        member = next((members[name] for name in names if name in members and members[name].isfile()), None)
        if member is None:
            raise ValueError('Missing regular boot artifact: ' + ' or '.join(names))
        with tar.extractfile(member) as src, (dest / output).open('wb') as out:
            shutil.copyfileobj(src, out)
    kernel = (dest / 'zImage').read_bytes()
    if len(kernel) < 48 or struct.unpack_from('<I', kernel, 36)[0] != 0x016f2818:
        raise ValueError('Debian kernel is not an ARM zImage')
    config = (dest / 'kernel.config').read_text()
    for option in ['CONFIG_ARCH_ROCKCHIP=y', 'CONFIG_ARCH_MULTI_V7=y']:
        if option not in config:
            raise ValueError('Kernel configuration lacks ' + option)
    if release == '7.3.4+deb13-armmp' and sha_file(dest / 'zImage') == fix_iommu_oas.ORIGINAL:
        (dest / 'zImage').write_bytes(fix_iommu_oas.patch(kernel))
        print('Applied the ARM32 IOMMU output address width fix to the boot kernel')
    return release


def make_boot_script(dest, partuuid, mkimage):
    text = f'''# RK3288 Debian armhf experiment; no saveenv or eMMC commands.
setenv kernel_addr_r 0x02000000
setenv ramdisk_addr_r 0x08000000
setenv fdt_addr_r 0x0f000000
if test -z "${{debian_mmc}}"; then setenv debian_mmc 0; fi
setenv bootargs "console=ttyS2,115200n8 earlycon=uart8250,mmio32,0xff690000 root=PARTUUID={partuuid} rootfstype=ext4 rootwait rw fsck.repair=no net.ifnames=0 panic=0"
if fatload mmc ${{debian_mmc}}:1 ${{kernel_addr_r}} zImage; then
  if fatload mmc ${{debian_mmc}}:1 ${{ramdisk_addr_r}} initrd.img; then
    setenv initrd_bytes ${{filesize}}
    if fatload mmc ${{debian_mmc}}:1 ${{fdt_addr_r}} board.dtb; then
      bootz ${{kernel_addr_r}} ${{ramdisk_addr_r}}:${{initrd_bytes}} ${{fdt_addr_r}}
    fi
  fi
fi
echo "Debian boot failed; inspect UART. No eMMC writes requested."
'''
    (dest / 'boot.cmd').write_text(text)
    run(mkimage, '-A', 'arm', '-O', 'linux', '-T', 'script', '-C', 'none',
        '-n', 'RK3288 Debian armhf', '-d', dest / 'boot.cmd', dest / 'boot.scr', stdout=subprocess.DEVNULL)
    return text


def build(a):
    test_fixture = bool(getattr(a, 'test_fixture', False))
    source = regular(a.rootfs)
    dtb = regular(a.dtb)
    bootdir = a.bootloader.resolve()
    components = json.loads((bootdir / 'components.json').read_text())
    for component in components['files']:
        p = regular(bootdir / component['file'])
        if sha_file(p) != component['sha256']:
            raise ValueError('Boot component changed: ' + component['file'])
    image = a.output.resolve()
    if image.exists():
        raise ValueError('Refusing to overwrite an existing image: ' + str(image))
    image.parent.mkdir(parents=True, exist_ok=True)
    size = a.size_mib * MIB
    disk_id = secrets.randbits(32) or 1
    partuuid = f'{disk_id:08x}-02'
    fs_uuid = str(uuid.uuid4())
    mbr = make_mbr(size, disk_id)
    if size < 1024 * MIB:
        raise ValueError('Use an image of at least 1024 MiB')
    mkimage = a.mkimage or shutil.which('mkimage')
    if not mkimage:
        fallback = ROOT.parent / 'sd-rescue/build/u-boot-2025.01/tools/mkimage'
        mkimage = str(fallback) if fallback.is_file() else None
    if not mkimage:
        raise ValueError('Install u-boot-tools or pass --mkimage')
    for tool in ['mkfs.vfat', 'mcopy', 'mke2fs', 'debugfs', 'e2fsck']:
        if not shutil.which(tool):
            raise ValueError('Missing host tool: ' + tool)
    with tempfile.TemporaryDirectory(prefix='rk3288-debian-') as work:
        work = Path(work)
        payload = work / 'fat'
        payload.mkdir()
        tar, members = archive_files(source)
        try:
            release = extract_boot(tar, members, payload)
        finally:
            tar.close()
        dt_validation = json.loads((dtb.parent/'VALIDATION.json').read_text())
        expected_dtb = next((x for x in dt_validation['compiled'] if x['file'] == dtb.name), None)
        if not expected_dtb or sha_file(dtb) != expected_dtb['sha256']:
            raise ValueError('DTB does not match its preparation record')
        root_metadata = {}
        if not test_fixture:
            root_metadata_path = Path(str(source)+'.json')
            if not root_metadata_path.is_file():
                raise ValueError('Missing rootfs.tar.json from the rootfs builder')
            root_metadata = json.loads(root_metadata_path.read_text())
            if root_metadata['sha256'] != sha_file(source) or root_metadata['architecture'] != 'armhf' or root_metadata['kernel_release'] != release:
                raise ValueError('Rootfs source metadata mismatch')
            tag = 'v'+release.split('+',1)[0]
            if dt_validation['sources']['tag'] != tag:
                raise ValueError(f'DT source version must match {tag}; rebuild DTB using prepare-sources.py --tag {tag} --output a-new-directory')
        shutil.copy2(dtb, payload / 'board.dtb')
        dt_status = subprocess.check_output(['fdtget', '-t', 's', str(dtb), '/mmc@ff0f0000', 'status'], text=True).strip()
        if dt_status != 'disabled':
            raise ValueError('Experimental image DT must keep eMMC disabled')
        # Bound load regions independently of the current package sizes.
        if (payload / 'zImage').stat().st_size > 32 * MIB or (payload / 'initrd.img').stat().st_size > 96 * MIB or dtb.stat().st_size > 4 * MIB:
            raise ValueError('Kernel/initrd/DTB exceeds the documented RAM load regions')
        boot_script = make_boot_script(payload, partuuid, mkimage)
        fstab = f'PARTUUID={partuuid} / ext4 defaults,noatime,errors=remount-ro 0 1\n'
        fstab += 'tmpfs /tmp tmpfs nosuid,nodev,size=128M 0 0\n'
        fstab += 'LABEL=RKDEBBOOT /boot/firmware vfat defaults,noauto,ro,nofail 0 0\n'
        (work / 'fstab').write_text(fstab)
        ext4 = work / 'rootfs.ext4'
        with ext4.open('wb') as f:
            f.truncate(size - ROOT_START)
        # Modern e2fsprogs imports tar metadata directly: numeric UID/GID,
        # modes, links and device nodes never pass through a host extraction.
        run('mke2fs', '-q', '-t', 'ext4', '-F', '-b', '4096', '-m', '0',
            '-U', fs_uuid, '-L', 'RKDEBROOT', '-d', source,
            '-E', 'lazy_itable_init=0,lazy_journal_init=0', ext4)
        commands = work / 'debugfs.commands'
        commands.write_text(f'rm /etc/fstab\nwrite {work}/fstab /etc/fstab\nmkdir /boot/firmware\n')
        run('debugfs', '-w', '-f', commands, ext4, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        actual_fstab = subprocess.check_output(['debugfs', '-R', 'cat /etc/fstab', str(ext4)], stderr=subprocess.DEVNULL).decode()
        if actual_fstab != fstab:
            raise ValueError('Root fstab did not receive the image PARTUUID')
        run('e2fsck', '-fn', ext4, stdout=subprocess.DEVNULL)
        root_sha = sha_file(ext4)
        regions = []
        with image.open('xb') as f:
            f.truncate(size)
            f.write(mbr)
            container = regular(bootdir / 'u-boot-rockchip.bin').read_bytes()
            f.seek(32768)
            f.write(container)
            def put(name, offset, data, bound=None):
                if bound is not None and len(data) > bound:
                    raise ValueError(name + ' exceeds reserved region')
                f.seek(offset)
                f.write(data)
                regions.append(dict(name=name, offset_bytes=offset, bytes=len(data), sha256=hashlib.sha256(data).hexdigest()))
            if a.boot_route == 'dual':
                # Only unused, zero/FF container padding can hold legacy PARM.
                padding = container[4*MIB-32768:8*MIB-32768]
                if set(padding) - {0, 255}:
                    raise ValueError('Legacy PARM would overwrite unknown boot code')
                ramdisk = (payload / 'initrd.img').read_bytes()
                ramdisk += bytes(-len(ramdisk) % 4)
                (work / 'ramdisk-aligned').write_bytes(ramdisk)
                maker = work / 'mkbootimg'
                run('gcc', '-O2', '-Wno-deprecated-declarations', '-o', maker, bootdir / 'mkbootimg.c', '-I', bootdir, '-lcrypto')
                packed = work / 'boot.img'
                run(maker, '--kernel', payload / 'zImage', '--ramdisk', work / 'ramdisk-aligned',
                    '--pagesize', '16384', '--kernel_offset', '0x60408000',
                    '--ramdisk_offset', '0x62000000', '--second_offset', '0x60f00000',
                    '--tags_offset', '0x60088000', '--board', 'rk3288-debian', '-o', packed)
                boot = packed.read_bytes()
                if len(boot) > 32 * MIB:
                    raise ValueError('Legacy boot exceeds 32 MiB; reduce early modules or use --boot-route mainline')
                boot += bytes(32 * MIB - len(boot))
                resource_tool = regular(a.resource_tool or bootdir / 'resource_tool')
                resource = work / 'resource.img'
                # The public packer uses the canonical rk-kernel.dtb filename.
                shutil.copy2(dtb, work / 'rk-kernel.dtb')
                run(resource_tool, '--pack', '--image=' + str(resource), 'rk-kernel.dtb', cwd=work, stdout=subprocess.DEVNULL)
                parameter = ('FIRMWARE_VER:5.0.0\r\nMACHINE_MODEL:rk3288\r\nMACHINE_ID:007\r\n'
                             'MANUFACTURER:RK3288\r\nMAGIC: 0x5041524B\r\nATAG: 0x60000800\r\n'
                             'MACHINE: 3288\r\nCHECK_MASK: 0x80\r\nPWR_HLD: 0,0,A,0,1\r\n'
                             'CMDLINE:console=ttyS2,115200n8 earlycon=uart8250,mmio32,0xff690000 '
                             f'root=PARTUUID={partuuid} rootfstype=ext4 rootwait rw fsck.repair=no net.ifnames=0 panic=0 '
                             'mtdparts=rk29xxnand:0x00002000@0x00002000(uboot),0x00002000@0x00004000(misc),'
                             '0x00008000@0x00006000(resource),0x00008000@0x0000e000(kernel),'
                             '0x00010000@0x00016000(boot),0x00010000@0x00026000(recovery),'
                             '0x00010000@0x00036000(backup)\r\n').encode()
                parm = legacy_blob(b'PARM', parameter, bootdir / 'rkcrc.h')
                area = bytearray(4 * MIB)
                for n in range(4):
                    area[n*MIB:n*MIB+len(parm)] = parm
                put('parameter', 4*MIB, area, 4*MIB)
                put('misc', 12*MIB, bytes(4*MIB), 4*MIB)
                put('resource', 16*MIB, resource.read_bytes(), 16*MIB)
                put('kernel', 32*MIB, legacy_blob(b'KRNL', (payload/'zImage').read_bytes(), bootdir/'rkcrc.h'), 16*MIB)
                for name, offset in [('boot', 48), ('recovery', 80), ('backup', 112)]:
                    put(name, offset*MIB, boot, 32*MIB)
        sparse_copy(ext4, image, ROOT_START)
        # Use a separate, fully bounded FAT file, so formatting cannot touch raw
        # boot regions or the ext4 root partition.
        fat = work / 'boot.fat'
        with fat.open('wb') as f:
            f.truncate(ROOT_START - FAT_START)
        run('mkfs.vfat', '-F', '32', '-n', 'RKDEBBOOT', '-h', FAT_START//512, fat, stdout=subprocess.DEVNULL)
        (payload/'README.txt').write_text('Debian armhf + experimental RK3288 board support. eMMC disabled.\nSee debian/README.md. No original Android userdata is included.\n')
        (payload/'BUILD.json').write_text(json.dumps(dict(kernel_release=release, root_partuuid=partuuid,
            board_dtb=dtb.name, board_hardware_tested=False, boot_route=a.boot_route), indent=2))
        payload_files = []
        for p in sorted(payload.iterdir()):
            run('mcopy', '-i', fat, p, '::/')
            payload_files.append(dict(file=p.name, bytes=p.stat().st_size, sha256=sha_file(p)))
        sparse_copy(fat, image, FAT_START)
        manifest = dict(image=image.name, image_bytes=size, image_sha256=sha_file(image),
            created_at=datetime.datetime.now().astimezone().isoformat(), architecture='armhf', suite='trixie', test_fixture=test_fixture,
            kernel_release=release, rootfs_source=dict(file=source.name, sha256=sha_file(source), profile=root_metadata.get('profile','fixture'), lab_serial_root_autologin=root_metadata.get('lab_serial_root_autologin',False)),
            board_dtb=dict(file=dtb.name, sha256=sha_file(dtb), source_tag=dt_validation['sources']['tag']), board_hardware_tested=False,
            independent_bootrom_to_sd_tested=False, legacy_modern_kernel_boot_tested=False,
            emmc_disabled=True, original_userdata_included=False, boot_route=a.boot_route,
            root_partuuid=partuuid, root_filesystem_uuid=fs_uuid,
            partitions=[dict(number=1,type='FAT32',offset_bytes=FAT_START,bytes=ROOT_START-FAT_START),
                        dict(number=2,type='ext4',offset_bytes=ROOT_START,bytes=size-ROOT_START,sha256=root_sha)],
            raw_regions=regions, payload=payload_files,
            boot_script=boot_script, boot_components=components)
        manifest_path = Path(str(image) + '.json')
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
        Path(str(image)+'.sha256').write_text(manifest['image_sha256']+'  '+image.name+'\n')
        print(json.dumps({k:manifest[k] for k in ['image','image_bytes','image_sha256','kernel_release','root_partuuid','boot_route','board_hardware_tested']},indent=2))
        return manifest_path


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rootfs', type=Path, required=True)
    p.add_argument('--dtb', type=Path, default=ROOT/'build/dtb/rk3288-7288mb.dtb')
    p.add_argument('--bootloader', type=Path, default=ROOT/'cache/bootloader')
    p.add_argument('--output', type=Path, default=ROOT/'output/rk3288-debian-trixie-armhf.img')
    p.add_argument('--size-mib', type=int, default=4096)
    p.add_argument('--boot-route', choices=['dual','mainline'], default='dual')
    p.add_argument('--mkimage')
    p.add_argument('--resource-tool', type=Path)
    args = p.parse_args()
    try:
        path = build(args)
        run('python3', ROOT/'scripts/verify-sd.py', '--manifest', path, '--bootloader', args.bootloader)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
