#!/usr/bin/env python3
"""Inspect by default; write only an explicitly identified, unmounted SD disk."""
import argparse
import datetime
import fcntl
import hashlib
import json
import mmap
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import time
from image_common import regular, sha_file, MIB

ROOT = Path(__file__).resolve().parents[1]


def validate_tree(tree):
    if len(tree) != 1:
        raise ValueError('Expected one whole disk')
    top = tree[0]
    if top.get('type') != 'disk' or not top.get('rm') or top.get('tran') not in ('usb', 'mmc'):
        raise ValueError('Only removable USB/MMC whole disks are accepted')
    def visit(node):
        if node.get('type') not in ('disk','part'):
            raise ValueError('Active mapped device on target: ' + node['name'])
        if any(node.get('mountpoints') or []):
            raise ValueError('Disk or child is mounted/active swap: ' + node['name'])
        if node.get('ro'):
            raise ValueError('Read-only target: ' + node['name'])
        for child in node.get('children', []):
            visit(child)
    visit(top)
    return top


def inspect(device):
    device = device.resolve(strict=True)
    st = device.stat()
    if not stat.S_ISBLK(st.st_mode):
        raise ValueError('Target is not a block device')
    tree = json.loads(subprocess.check_output(['lsblk', '-J', '-b', '-o',
        'NAME,PATH,SIZE,TYPE,MOUNTPOINTS,MODEL,SERIAL,TRAN,RM,RO', str(device)], text=True))['blockdevices']
    top = validate_tree(tree)
    sysdir = Path('/sys/dev/block') / f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}'
    if (sysdir / 'partition').exists():
        raise ValueError('A whole disk is required')
    def all_nodes(node):
        yield node
        for child in node.get('children', []):
            yield from all_nodes(child)
    for node in all_nodes(top):
        entry = Path('/sys/class/block') / Path(node['path']).resolve().name
        if (entry/'holders').exists() and any((entry/'holders').iterdir()):
            raise ValueError('Target has active device-mapper/RAID holders')
    properties = subprocess.check_output(['udevadm', 'info', '--query=property', '--name='+str(device)], text=True)
    properties = dict(line.split('=',1) for line in properties.splitlines() if '=' in line)
    identity = properties.get('ID_SERIAL')
    if not identity and (sysdir/'device/cid').exists():
        identity = 'MMC-CID:'+ (sysdir/'device/cid').read_text().strip()
    if not identity:
        raise ValueError('No stable reader serial or card CID available')
    return dict(device=str(device), identity=identity, diskseq=(sysdir/'diskseq').read_text().strip(),
                capacity=int((sysdir/'size').read_text())*512, rdev=st.st_rdev, tree=tree)


def open_disk(state, write):
    if os.geteuid() == 0:
        return os.open(state['device'], (os.O_RDWR if write else os.O_RDONLY) | os.O_EXCL)
    try:
        import gi
        gi.require_version('Gio','2.0')
        from gi.repository import Gio, GLib
    except ImportError as error:
        raise RuntimeError('Install python3-gi / PyGObject for UDisks2, or run this same command as root') from error
    conn = Gio.bus_get_sync(Gio.BusType.SYSTEM,None)
    result = conn.call_sync('org.freedesktop.UDisks2','/org/freedesktop/UDisks2',
        'org.freedesktop.DBus.ObjectManager','GetManagedObjects',None,None,Gio.DBusCallFlags.NONE,-1,None).unpack()[0]
    object_path = None
    for path, interfaces in result.items():
        block = interfaces.get('org.freedesktop.UDisks2.Block')
        if block and bytes(block['Device']).rstrip(b'\0').decode() == state['device']:
            object_path = path; break
    if object_path is None:
        raise RuntimeError('Disk is not managed by UDisks2')
    print('Waiting for desktop disk authorization if requested...', flush=True)
    reply, descriptors = conn.call_with_unix_fd_list_sync(
        'org.freedesktop.UDisks2', object_path, 'org.freedesktop.UDisks2.Block',
        'OpenForRestore' if write else 'OpenForBackup',
        GLib.Variant('(a{sv})',({},)), GLib.VariantType.new('(h)'),
        Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, 300000, None, None)
    return descriptors.get(reply.unpack()[0])


def check_fd(fd, state):
    if os.fstat(fd).st_rdev != state['rdev']:
        raise ValueError('Opened disk identity changed')
    capacity = struct.unpack('Q',fcntl.ioctl(fd,0x80081272,bytes(8)))[0]
    current = inspect(Path(state['device']))
    for key in ['identity','diskseq','capacity','rdev']:
        if current[key] != state[key]:
            raise ValueError('Target changed while waiting for authorization: '+key)
    if capacity != state['capacity']:
        raise ValueError('Opened disk capacity changed')


def write_and_verify(a, manifest, image, state):
    os.umask(0o077)
    a.records.mkdir(parents=True,exist_ok=True)
    record_path = a.records / ('write-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'.json')
    record = dict(target=state, image=str(image), image_bytes=manifest['image_bytes'],
        expected_sha256=manifest['image_sha256'], written_bytes=0,
        write_completed=False, readback_verified=False, verify_only=a.verify_only,
        started_at=datetime.datetime.now().astimezone().isoformat())
    def save(): record_path.write_text(json.dumps(record,indent=2)+'\n')
    save()
    try:
        if not a.verify_only:
            fd = open_disk(state,True)
            try:
                check_fd(fd,state)
                last=time.monotonic()
                with image.open('rb') as source:
                    while chunk:=source.read(4*MIB):
                        view=memoryview(chunk)
                        while view:
                            count=os.write(fd,view)
                            if count<=0: raise OSError('Short disk write')
                            view=view[count:];record['written_bytes']+=count
                        if time.monotonic()-last>=10:
                            print(f"WRITE {record['written_bytes']}/{manifest['image_bytes']}",flush=True)
                            save();last=time.monotonic()
                os.fsync(fd)
                record['write_completed']=record['written_bytes']==manifest['image_bytes']
                save()
            finally: os.close(fd)
        fd=open_disk(state,False)
        try:
            check_fd(fd,state)
            fcntl.fcntl(fd,fcntl.F_SETFL,fcntl.fcntl(fd,fcntl.F_GETFL)|os.O_DIRECT)
            h=hashlib.sha256();total=0;last=time.monotonic()
            with mmap.mmap(-1,4*MIB) as buffer:
                while total<manifest['image_bytes']:
                    size=min(4*MIB,manifest['image_bytes']-total)
                    view=memoryview(buffer)[:size]
                    count=os.readv(fd,[view])
                    if count<=0: raise OSError('Short direct readback')
                    h.update(view[:count]);view.release();total+=count
                    if time.monotonic()-last>=10:
                        print(f"READBACK {total}/{manifest['image_bytes']}",flush=True);last=time.monotonic()
            record.update(readback_bytes=total,readback_sha256=h.hexdigest(),readback_cache_bypass='O_DIRECT')
            if h.hexdigest()!=manifest['image_sha256']: raise ValueError('SD readback hash mismatch')
            record['readback_verified']=True
        finally: os.close(fd)
        if not a.no_eject:
            completed=subprocess.run(['udisksctl','power-off','-b',state['device'],'--no-user-interaction'],capture_output=True,text=True)
            record['safe_eject']=dict(exit_code=completed.returncode,
                device_disappeared=not Path(state['device']).exists(),
                output=(completed.stdout+completed.stderr).strip())
    except BaseException as error:
        record['error']=type(error).__name__+': '+str(error)
        raise
    finally:
        record['ended_at']=datetime.datetime.now().astimezone().isoformat();save()
        print('Record:',record_path,flush=True)
    print('Direct SD readback SHA-256 matches. Safe eject:',record.get('safe_eject'),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--device',type=Path,required=True)
    action=p.add_mutually_exclusive_group()
    action.add_argument('--execute',action='store_true')
    action.add_argument('--verify-only',action='store_true')
    p.add_argument('--expected-id')
    p.add_argument('--diskseq')
    p.add_argument('--no-eject',action='store_true')
    p.add_argument('--records',type=Path,default=ROOT/'output/write-records')
    a=p.parse_args()
    manifest=json.loads(a.manifest.read_text())
    if Path(manifest['image']).name!=manifest['image']:
        raise ValueError('Manifest image must be a filename in its own directory')
    image=regular(a.manifest.resolve().parent/manifest['image'])
    if image.stat().st_size!=manifest['image_bytes'] or sha_file(image)!=manifest['image_sha256']:
        raise ValueError('Source image size/hash mismatch')
    if manifest.get('test_fixture'):
        raise ValueError('Test fixture images cannot be flashed')
    state=inspect(a.device)
    if state['capacity']<manifest['image_bytes']:
        raise ValueError('SD card is smaller than image')
    print(json.dumps(state,indent=2),flush=True)
    if not (a.execute or a.verify_only):
        print('INSPECTION ONLY. To write, repeat with --execute --expected-id ID --diskseq N; use the displayed identity.')
        return
    if a.expected_id!=state['identity'] or a.diskseq!=state['diskseq']:
        raise ValueError('Explicit --expected-id and current --diskseq must match inspection')
    write_and_verify(a,manifest,image,state)


if __name__=='__main__':
    try: main()
    except (ValueError,OSError,RuntimeError,subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
