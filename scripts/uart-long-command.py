#!/usr/bin/env python3
"""Record one UART command with live output for long SD maintenance jobs."""
import argparse
import codecs
import datetime
import json
import os
from pathlib import Path
import re
import signal
import sys
import time
import uuid
import serial

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('name')
p.add_argument('command')
p.add_argument('--directory', type=Path, required=True)
p.add_argument('--timeout', type=float, default=60)
a = p.parse_args()
if len(a.command.encode()) > 850:
    p.error('UART interactive line too long; transfer a script and invoke it with a short command')
a.directory.mkdir(parents=True, exist_ok=True)
paused = []
for entry in Path('/proc').iterdir():
    if not entry.name.isdecimal():
        continue
    try:
        args = (entry / 'cmdline').read_bytes().split(b'\0')
        if args and Path(os.fsdecode(args[0])).name == 'picocom' and b'/dev/ttyUSB0' in args:
            if entry.stat().st_uid != os.getuid():
                raise RuntimeError('UART reader belongs to another user')
            pid = int(entry.name)
            os.kill(pid, signal.SIGSTOP)
            paused.append(pid)
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        pass
marker = '__LONG_' + uuid.uuid4().hex[:12] + '__'
raw = bytearray()
started = datetime.datetime.now().astimezone().isoformat()
match = None
decoder = codecs.getincrementaldecoder('utf-8')('replace')
try:
    with serial.Serial('/dev/ttyUSB0', 115200, timeout=.2) as uart, (a.directory / (a.name + '.bin')).open('wb') as output:
        uart.write((a.command + '; command_rc=$?; echo; echo ' + marker + ':$command_rc\r').encode())
        uart.flush()
        deadline = time.monotonic() + a.timeout
        while time.monotonic() < deadline:
            block = uart.read(16384)
            if not block:
                continue
            raw.extend(block)
            output.write(block)
            output.flush()
            sys.stdout.write(decoder.decode(block).replace('\r', ''))
            sys.stdout.flush()
            match = re.search(rb'\n' + marker.encode() + rb':(\d+)\r?\n', raw)
            if match:
                break
finally:
    for pid in paused:
        try:
            os.kill(pid, signal.SIGCONT)
        except ProcessLookupError:
            pass
    clean = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', raw.decode('utf8', 'replace')).replace('\r', '')
    (a.directory / (a.name + '.txt')).write_text(clean)
    (a.directory / (a.name + '.json')).write_text(json.dumps(dict(command=a.command, started_at=started, ended_at=datetime.datetime.now().astimezone().isoformat(), completed=bool(match), exit_code=int(match[1]) if match else None), indent=2) + '\n')
if not match:
    raise SystemExit('Completion marker missing; inspect UART state before sending another command')
raise SystemExit(int(match[1]))
