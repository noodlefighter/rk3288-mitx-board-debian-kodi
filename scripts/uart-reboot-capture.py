#!/usr/bin/env python3
"""Capture a reboot until a specified new-console marker appears."""
import argparse
import datetime
import json
from pathlib import Path
import re
import time
import serial

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--directory', type=Path, required=True)
p.add_argument('--name', required=True)
p.add_argument('--command', default='sync; systemctl reboot')
p.add_argument('--ready', required=True)
p.add_argument('--kernel', default='Linux version 6.12')
p.add_argument('--timeout', type=float, default=90)
a = p.parse_args()
raw = bytearray()
started = datetime.datetime.now().astimezone().isoformat()
passed = False
try:
    with serial.Serial('/dev/ttyUSB0', 115200, timeout=.2) as uart:
        uart.write((a.command + '\r').encode())
        uart.flush()
        end = time.monotonic() + a.timeout
        while time.monotonic() < end:
            raw.extend(uart.read(16384))
            # The old command/prompt before the new kernel cannot satisfy ready.
            kernel = raw.find(a.kernel.encode())
            if kernel >= 0 and a.ready.encode() in raw[kernel:]:
                passed = True
                break
finally:
    a.directory.mkdir(parents=True, exist_ok=True)
    (a.directory / (a.name + '.bin')).write_bytes(raw)
    clean = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', raw.decode('utf8', 'replace')).replace('\r', '')
    (a.directory / (a.name + '.txt')).write_text(clean)
    (a.directory / (a.name + '.json')).write_text(json.dumps(dict(command=a.command, ready=a.ready, started_at=started, ended_at=datetime.datetime.now().astimezone().isoformat(), completed=passed, exit_code=0 if passed else None), indent=2) + '\n')
    print(clean[-14000:])
raise SystemExit(0 if passed else 1)
