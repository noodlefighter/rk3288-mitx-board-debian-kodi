"""Integration tests use synthetic payloads; no test image may be flashed."""
import argparse
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from image_common import make_mbr, MIB, ROOT_START

def load(name):
    spec=importlib.util.spec_from_file_location(name.replace('-','_'),ROOT/'scripts'/f'{name}.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

class ImageTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='rk3288-image-test-')
        cls.work=Path(cls.temp.name)
        cls.tar=cls.work/'synthetic-rootfs.tar'
        release='6.12.0-fixture-armmp'
        kernel=bytearray(64);struct.pack_into('<I',kernel,36,0x016f2818)
        files={
            f'boot/vmlinuz-{release}':bytes(kernel),
            f'boot/initrd.img-{release}':b'synthetic-initramfs-not-for-boot',
            f'boot/config-{release}':b'CONFIG_ARCH_ROCKCHIP=y\nCONFIG_ARCH_MULTI_V7=y\n',
            'usr/share/rk3288-build/kernel-release':release.encode()+b'\n',
            'etc/fstab':b'# fixture\n',
            'etc/shadow':b'root:*:20000:0:99999:7:::\n',
            'etc/os-release':b'ID=fixture\n',
        }
        directories=set()
        for name in files:
            directories.update(str(p) for p in Path(name).parents if str(p)!='.')
        with tarfile.open(cls.tar,'w') as archive:
            for name in sorted(directories,key=lambda x:(x.count('/'),x)):
                t=tarfile.TarInfo(name);t.type=tarfile.DIRTYPE;t.mode=0o755;t.uid=t.gid=0
                archive.addfile(t)
            for name,data in files.items():
                t=tarfile.TarInfo(name);t.uid=0;t.gid=42 if name=='etc/shadow' else 0
                t.mode=0o640 if name=='etc/shadow' else 0o644;t.size=len(data)
                archive.addfile(t,io.BytesIO(data))
        cls.packer=load('pack-sd');cls.writer=load('write-sd')
        cls.image=cls.work/'fixture.img'
        dtb = ROOT / 'build/dtb/rk3288-7288mb.dtb'
        bootloader = ROOT / 'cache/bootloader'
        boot_route = 'dual'
        mkimage = None
        if not dtb.is_file() or not (bootloader / 'components.json').is_file():
            # A fresh clone has no prepared board inputs. Use synthetic files to
            # exercise layout, filesystems, and write protection in this case.
            dtb = cls.work / 'fixture.dtb'
            dts = dtb.with_suffix('.dts')
            dts.write_text('/dts-v1/; / { mmc@ff0f0000 { status = "disabled"; }; };\n')
            subprocess.run(['dtc', '-q', '-I', 'dts', '-O', 'dtb',
                            '-o', str(dtb), str(dts)], check=True)
            (cls.work / 'VALIDATION.json').write_text(json.dumps({
                'sources': {'tag': 'v6.12.122'},
                'compiled': [{'file': dtb.name,
                              'sha256': hashlib.sha256(dtb.read_bytes()).hexdigest()}],
            }))
            bootloader = cls.work / 'fixture-bootloader'
            bootloader.mkdir()
            (bootloader / 'u-boot-rockchip.bin').write_bytes(b'synthetic U-Boot fixture')
            (bootloader / 'components.json').write_text(json.dumps({'files': []}))
            mkimage = cls.work / 'fixture-mkimage'
            mkimage.write_text('#!/bin/sh\nshift "$(expr "$#" - 2)"\ncp -- "$1" "$2"\n')
            mkimage.chmod(0o755)
            boot_route = 'mainline'
        cls.args = argparse.Namespace(rootfs=cls.tar, dtb=dtb, bootloader=bootloader,
            output=cls.image, size_mib=1024, boot_route=boot_route, mkimage=mkimage,
            resource_tool=None, test_fixture=True)
        cls.manifest_path=cls.packer.build(cls.args)
        cls.manifest=json.loads(cls.manifest_path.read_text())
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_01_complete_image_verifies(self):
        subprocess.run([sys.executable,str(ROOT/'scripts/verify-sd.py'),'--manifest',str(self.manifest_path)],check=True)
        self.assertTrue(self.manifest['test_fixture'])
        self.assertFalse(self.manifest['original_userdata_included'])
        self.assertTrue(self.manifest['emmc_disabled'])
    def test_02_no_overwrite(self):
        with self.assertRaisesRegex(ValueError,'overwrite'):self.packer.build(self.args)
    def test_03_mutated_image_refused(self):
        with self.image.open('r+b') as f:
            f.seek(ROOT_START+2048);saved=f.read(1);f.seek(ROOT_START+2048);f.write(bytes([saved[0]^1]))
        try:
            p=subprocess.run([sys.executable,str(ROOT/'scripts/verify-sd.py'),'--manifest',str(self.manifest_path)],capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0);self.assertIn('mismatch',p.stderr)
        finally:
            with self.image.open('r+b') as f:f.seek(ROOT_START+2048);f.write(saved)
    def test_04_writer_refuses_fixture(self):
        p=subprocess.run([sys.executable,str(ROOT/'scripts/write-sd.py'),'--manifest',str(self.manifest_path),'--device',str(self.image),'--execute'],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0);self.assertIn('fixture images cannot be flashed',p.stderr)
    def test_05_system_and_mapped_disks_rejected(self):
        base=[dict(name='sda',path='/dev/sda',type='disk',rm=True,tran='usb',ro=False,mountpoints=[],
            children=[dict(name='sda1',path='/dev/sda1',type='part',ro=False,mountpoints=[])])]
        self.writer.validate_tree(base)
        for field,value in [('rm',False),('tran','nvme'),('type','part')]:
            bad=copy.deepcopy(base);bad[0][field]=value
            with self.assertRaises(ValueError):self.writer.validate_tree(bad)
        for mounted in ['/', '/home', '[SWAP]']:
            bad=copy.deepcopy(base);bad[0]['children'][0]['mountpoints']=[mounted]
            with self.assertRaises(ValueError):self.writer.validate_tree(bad)
        bad=copy.deepcopy(base);bad[0]['children'][0]['type']='crypt'
        with self.assertRaises(ValueError):self.writer.validate_tree(bad)
    def test_06_numeric_rootfs_ownership(self):
        fs=self.work/'ownership.ext4'
        with fs.open('wb') as f:f.truncate(64*MIB)
        subprocess.run(['mke2fs','-q','-t','ext4','-F','-d',str(self.tar),str(fs)],check=True)
        info=subprocess.check_output(['debugfs','-R','stat /etc/shadow',str(fs)],stderr=subprocess.DEVNULL,text=True)
        self.assertRegex(info,r'User:\s+0\s+Group:\s+42')
        self.assertIn('0640',info)
    def test_07_wrong_rootfs_metadata_refused(self):
        meta=dict(sha256=hashlib.sha256(self.tar.read_bytes()).hexdigest(),architecture='arm64',kernel_release='6.12.0-fixture-armmp')
        metadata=Path(str(self.tar)+'.json');metadata.write_text(json.dumps(meta))
        args=copy.copy(self.args);args.test_fixture=False;args.output=self.work/'rejected.img'
        with self.assertRaisesRegex(ValueError,'Rootfs source metadata mismatch'):self.packer.build(args)
        meta['architecture']='armhf';metadata.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError,'DT source version must match'):self.packer.build(args)
        self.assertFalse(args.output.exists())
        with self.assertRaisesRegex(ValueError,'not a block device'):self.writer.inspect(self.image)
    def test_08_mbr_bounds(self):
        with self.assertRaises(ValueError):make_mbr(ROOT_START,1)
        with self.assertRaises(ValueError):make_mbr(2**42,1)
        mbr=make_mbr(1024*MIB,0x12345678)
        self.assertEqual(struct.unpack_from('<I',mbr,440)[0],0x12345678)
        self.assertEqual(mbr[510:512],b'\x55\xaa')

if __name__=='__main__':unittest.main(verbosity=2)
