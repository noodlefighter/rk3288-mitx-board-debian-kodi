#!/usr/bin/env python3
"""Stage public SD boot components; never copy firmware dumps or userdata."""
import argparse
import hashlib
import json
import shutil
from urllib.request import urlopen
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--from-rescue', type=Path, default=ROOT.parent / 'sd-rescue')
p.add_argument('--output', type=Path, default=ROOT / 'cache/bootloader')
a = p.parse_args()
a.output.mkdir(parents=True, exist_ok=True)
files = [
    ('build/u-boot-2025.01/u-boot-rockchip.bin', 'u-boot-rockchip.bin', '29ff63f05c4719b12ce6def9a9af3677eb03ce00c2079564860a908974ba180c'),
    ('build/u-boot-2025.01/idbloader.img', 'idbloader.img', '4d5272ec0b668dfb11cadedce2e0ea9b4d16d152375c2a7ef21101c1cdeb2713'),
    ('packaging-sources/neo-mkbootimg.c', 'mkbootimg.c', '912cf6810df3f7995a7b78ce783d237a1496e7d2e71a2cba293842721c2c8fd3'),
    ('packaging-sources/neo-bootimg.h', 'bootimg.h', None),
    ('legacy-sources/rkcrc.h', 'rkcrc.h', 'b061d76dd6d462830ffc50cfda2721faa70f6dc603f7f5317f2ee53f59cb0b30'),
    ('sources/rkbin-LICENSE', 'rkbin-LICENSE', None),
    ('sources/rkbin-ddr-source.json', 'rkbin-ddr-source.json', None),
    ('configs/uboot.config', 'uboot.config', None),
    ('uboot/rk3288-rescue.dts', 'rk3288-rescue.dts', None),
    ('uboot/rk3288-rescue-u-boot.dtsi', 'rk3288-rescue-u-boot.dtsi', None),
]
records = []
for rel, name, expected in files:
    source = a.from_rescue / rel
    data = source.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if expected and digest != expected:
        raise SystemExit('Unexpected component hash: ' + str(source))
    shutil.copy2(source, a.output / name)
    records.append(dict(file=name, sha256=digest, bytes=len(data), source=str(source)))
result = dict(description='Public SD boot code and open packaging sources; no stock private partitions',
              uboot_version='2025.01', hardware_tested=False,
              independent_bootrom_to_sd_tested=False, files=records)
resource = a.output / 'resource_tool'
resource_url = 'https://raw.githubusercontent.com/rockchip-linux/rkbin/3e288fe814e059dd06833495f845cab04ac20a5c/tools/resource_tool'
if not resource.exists():
    with urlopen(resource_url, timeout=45) as response:
        resource.write_bytes(response.read())
resource.chmod(0o755)
resource_hash = hashlib.sha256(resource.read_bytes()).hexdigest()
if resource_hash != '246b732eba6c2d648cb8ad1342d0d6d6894b07c918e0e81a26fcace84228d83a':
    raise SystemExit('Unexpected resource_tool hash')
result['files'].append(dict(file='resource_tool', sha256=resource_hash, bytes=resource.stat().st_size, source=resource_url))
(a.output / 'components.json').write_text(json.dumps(result, indent=2) + '\n')
print('Prepared', len(records), 'public boot components; no backup data included.')
