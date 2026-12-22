#!/usr/bin/env python3
"""Fetch the small, versioned upstream DT include closure; record every hash."""
import argparse
import hashlib
import json
import posixpath
import re
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SOC = 'arch/arm/boot/dts/rockchip/rk3288.dtsi'
INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)


def prepare(destination, repository, tag, refresh=False):
    destination = destination.resolve()
    lockpath = destination / 'sources.json'
    old = json.loads(lockpath.read_text()) if lockpath.exists() else None
    if old and (old['repository'] != repository or old['tag'] != tag):
        raise SystemExit('Source directory belongs to another version; choose a new directory')
    records = {}

    def get(rel):
        rel = posixpath.normpath(rel)
        if not rel.startswith(('include/', 'arch/arm/boot/dts/rockchip/')) or '..' in Path(rel).parts:
            raise ValueError('Unexpected upstream include: ' + rel)
        if rel in records:
            return
        target = destination / rel
        url = f'https://raw.githubusercontent.com/{repository}/{tag}/{rel}'
        if target.exists() and not refresh:
            data = target.read_bytes()
        else:
            with urlopen(url, timeout=45) as response:
                data = response.read(2 * 1024 * 1024 + 1)
            if len(data) > 2 * 1024 * 1024:
                raise ValueError('Unexpectedly large DT source')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        if old and rel in old['files'] and digest != old['files'][rel]['sha256']:
            raise ValueError('Pinned source changed: ' + rel)
        records[rel] = dict(url=url, sha256=digest, bytes=len(data))
        for include in INCLUDE.findall(data.decode()):
            if include.startswith('dt-bindings/'):
                child = 'include/' + include
            else:
                child = posixpath.normpath(posixpath.join(posixpath.dirname(rel), include))
            get(child)

    get(SOC)
    for header in ['gpio/gpio.h', 'pinctrl/rockchip.h', 'interrupt-controller/irq.h', 'pwm/pwm.h']:
        get('include/dt-bindings/' + header)
    # A reference for binding review, not an imported board wiring description.
    get('arch/arm/boot/dts/rockchip/rk3288-tinker.dts')
    result = dict(repository=repository, tag=tag, files=records,
                  purpose='Device-tree source closure; SHA-256 records integrity, not an independent signature')
    lockpath.write_text(json.dumps(result, indent=2) + '\n')
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    config = json.loads((ROOT / 'config/board.json').read_text())
    p.add_argument('--output', type=Path, default=ROOT / 'cache/linux-dt')
    p.add_argument('--repository', default=config['dt_source_repository'])
    p.add_argument('--tag', default=config['dt_source_tag'])
    p.add_argument('--refresh', action='store_true')
    a = p.parse_args()
    result = prepare(a.output, a.repository, a.tag, a.refresh)
    print(f"Prepared {len(result['files'])} upstream source files at {a.output} ({a.tag})")
