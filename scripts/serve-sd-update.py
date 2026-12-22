#!/usr/bin/env python3
"""Temporary LAN transfer service for one known RK3288 maintenance session."""
import argparse
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--serve-dir', type=Path, required=True)
p.add_argument('--backup-dir', type=Path, required=True)
p.add_argument('--bind', default='192.168.201.248')
p.add_argument('--port', type=int, default=8771)
p.add_argument('--board-ip', default='192.168.201.238')
a = p.parse_args()
base = a.serve_dir.resolve()
base.mkdir(parents=True, exist_ok=True)
backups = a.backup_dir.resolve()
backups.mkdir(mode=0o700, parents=True, exist_ok=True)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(base), **kwargs)

    def do_GET(self):
        name = urlsplit(self.path).path.removeprefix('/')
        allowed = {'ram-updater-boot.img', 'stage-ram.sh', 'ram-busybox', 'ram-upload',
                   'desktop.img.zst', 'desktop-image.json', 'backup-ready.txt',
                   'desktop-validate.sh'}
        allowed.add('test-pcm.sh')
        if self.client_address[0] != a.board_ip or name not in allowed:
            self.send_error(403)
            return
        super().do_GET()

    def do_POST(self):
        name = self.path.removeprefix('/upload/')
        if self.client_address[0] != a.board_ip or self.path != '/upload/' + name or name not in {'before-desktop.img.zst', 'desktop-screen.png', 'upload-probe.bin'}:
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            self.send_error(400)
            return
        expected = self.headers.get('X-Content-SHA256', '')
        if not 0 < size <= 2 * 1024**3 or not re.fullmatch('[0-9a-f]{64}', expected):
            self.send_error(400)
            return
        target = backups / name
        partial = backups / (name + '.partial')
        if target.exists() or partial.exists():
            self.send_error(409)
            return
        actual = hashlib.sha256()
        left = size
        with partial.open('xb') as output:
            os.chmod(partial, 0o600)
            while left:
                block = self.rfile.read(min(left, 1024 * 1024))
                if not block:
                    break
                output.write(block)
                actual.update(block)
                left -= len(block)
            output.flush()
            os.fsync(output.fileno())
        if left or actual.hexdigest() != expected:
            partial.unlink()
            self.send_error(400, 'Upload length or hash mismatch')
            return
        partial.rename(target)
        self.send_response(201)
        self.end_headers()
        self.wfile.write(f'STORED_SHA256={expected}\nSTORED_BYTES={size}\n'.encode())


print(f'RK3288 transfer server: {a.bind}:{a.port}, board {a.board_ip}', flush=True)
ThreadingHTTPServer((a.bind, a.port), Handler).serve_forever()
