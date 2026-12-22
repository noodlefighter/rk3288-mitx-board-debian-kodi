#!/usr/bin/env python3
"""Check compiled board invariants; this is not a dtbs_check substitute."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

out, sources = map(Path, sys.argv[1:3])
profiles = sys.argv[3:] or ['rk3288-7288mb', 'rk3288-7288mb-hdmi', 'rk3288-7288mb-desktop',
                           'rk3288-7288mb-audio', 'rk3288-7288mb-lxde']

def prop(path, node, name, kind='s'):
    return subprocess.check_output(['fdtget', '-t', kind, str(path), node, name], text=True).strip()

checks = []
for name in profiles:
    path = out / (name + '.dtb')
    assert 'rockchip,rk3288' in prop(path, '/', 'compatible')
    assert prop(path, '/memory@0', 'reg', 'x') == '0 0 0 80000000'
    assert prop(path, '/mmc@ff0f0000', 'status') == 'disabled'
    assert prop(path, '/mmc@ff0c0000', 'status') == 'okay'
    assert prop(path, '/mmc@ff0c0000', 'max-frequency', 'u') == '25000000'
    assert prop(path, '/chosen', 'stdout-path') == 'serial2:115200n8'
    assert prop(path, '/ethernet@ff290000', 'tx_delay', 'x') == '28'
    assert prop(path, '/ethernet@ff290000', 'rx_delay', 'x') == '19'
    assert prop(path, '/syscon@ff770000/usbphy', 'status') == 'okay'
    for controller in ['/usb@ff500000', '/usb@ff540000']:
        assert prop(path, controller, 'status') == 'okay'
    if name.endswith(('-hdmi', '-audio', '-lxde', '-media')):
        assert prop(path, '/hdmi@ff980000', 'status') == 'okay'
        assert prop(path, '/vop@ff930000', 'status') == 'okay'
        assert prop(path, '/gpu@ffa30000', 'status') == ('okay' if name.endswith('-media') else 'disabled')
        assert prop(path, '/usb@ff580000', 'status') == 'okay'
        assert prop(path, '/usb@ff580000', 'dr_mode') == 'host'
        assert prop(path, '/usb-otg-5v', 'gpio', 'u').split()[1:] == ['12', '0']
        assert prop(path, '/usb-otg-5v', 'enable-active-high') == ''
        assert prop(path, '/usb-otg-5v', 'regulator-always-on') == ''
        assert prop(path, '/syscon@ff770000/usbphy/usb-phy@320', 'vbus-supply', 'x') == prop(path, '/usb-otg-5v', 'phandle', 'x')
    if name.endswith(('-lxde', '-media')):
        assert prop(path, '/crypto@ff8a0000', 'status') == 'disabled'
    if name.endswith('-media'):
        video = '/video-codec@ff9c0000'
        iommu = '/iommu@ff9c0440'
        assert prop(path, video, 'compatible') == 'rockchip,rk3288-vdec'
        assert prop(path, video, 'status') == prop(path, iommu, 'status') == 'okay'
        assert prop(path, video, 'iommus', 'x') == prop(path, iommu, 'phandle', 'x')
        assert prop(path, video, 'power-domains', 'x') == prop(path, iommu, 'power-domains', 'x')
    if name.endswith(('-audio', '-lxde', '-media')):
        assert prop(path, '/i2c@ff660000', 'status') == 'okay'
        assert prop(path, '/i2c@ff660000/codec@1a', 'compatible') == 'wlf,wm8960'
        assert prop(path, '/i2c@ff660000/codec@1a', 'reg', 'x') == '1a'
        assert prop(path, '/i2s@ff890000', 'status') == 'okay'
        assert prop(path, '/i2s@ff890000', 'rockchip,playback-channels', 'u') == '2'
        assert prop(path, '/i2s@ff890000', 'rockchip,capture-channels', 'u') == '2'
        assert prop(path, '/sound-wm8960', 'simple-audio-card,mclk-fs', 'u') == '256'
        cpu = '/sound-wm8960/simple-audio-card,cpu'
        codec = '/sound-wm8960/simple-audio-card,codec'
        assert prop(path, cpu, 'sound-dai', 'x') == prop(path, '/i2s@ff890000', 'phandle', 'x')
        assert prop(path, codec, 'sound-dai', 'x') == prop(path, '/i2c@ff660000/codec@1a', 'phandle', 'x')
        for link in (cpu, codec):
            assert prop(path, link, 'system-clock-frequency', 'u') == '12288000'
            assert prop(path, link, 'system-clock-fixed') == ''
        for master in ('bitclock-master', 'frame-master'):
            assert prop(path, '/sound-wm8960', 'simple-audio-card,' + master, 'x') == prop(path, cpu, 'phandle', 'x')
    checks.append(dict(file=path.name, bytes=path.stat().st_size,
                       sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
result = dict(compiled=checks, invariants_passed=True, dtbs_check_run=False,
              hardware_tested=False, sources=json.loads(sources.read_text()))
(out / 'VALIDATION.json').write_text(json.dumps(result, indent=2) + '\n')
print(f'Compiled {len(checks)} board DTBs; structural invariants passed.')
