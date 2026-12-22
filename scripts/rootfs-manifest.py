#!/usr/bin/env python3
import hashlib
import json
import sys
import tarfile
from pathlib import Path

path = Path(sys.argv[1])
with tarfile.open(path) as tar:
    members = {m.name.removeprefix('./'): m for m in tar}
    def read(name):
        f = tar.extractfile(members[name])
        return f.read().decode() if f else ''
    version = read('usr/share/rk3288-build/kernel-release').strip()
    architecture = read('var/lib/dpkg/arch').splitlines() if 'var/lib/dpkg/arch' in members else ['armhf']
    if architecture != ['armhf']:
        raise ValueError('Unexpected rootfs architectures: ' + repr(architecture))
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    result = dict(file=path.name, bytes=path.stat().st_size,
                  sha256=digest,
                  suite='trixie', architecture='armhf', kernel_release=version,
                  profile=sys.argv[2], lab_serial_root_autologin=sys.argv[3] == '1',
                  emmc_content_included=False, board_hardware_tested=False,
                  packages=read('usr/share/rk3288-build/packages.tsv').splitlines(),
                  early_modules=read('usr/share/rk3288-build/early-modules.txt').splitlines())
Path(str(path) + '.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({k: v for k, v in result.items() if k != 'packages'}, indent=2))
