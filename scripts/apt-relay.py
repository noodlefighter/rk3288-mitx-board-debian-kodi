#!/usr/bin/env python3
"""Optional local APT fetch relay: host-verified HTTPS upstream, unchanged bytes.

Useful where Docker's network cannot reach the mirror directly. It accepts only
public Debian hosts, listens on loopback, and lives only as long as the command.
APT still checks Debian archive signatures and package hashes independently.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import subprocess
import os
import tempfile
import threading
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--mirror', choices=['https://deb.debian.org','https://mirrors.ustc.edu.cn','https://mirrors.tuna.tsinghua.edu.cn'])
p.add_argument('command', nargs=argparse.REMAINDER)
a = p.parse_args()
command = a.command[1:] if a.command and a.command[0] == '--' else a.command
if not command:
    p.error('Pass a build command after --')
cache = ROOT/'cache/apt-fetch'
cache.mkdir(parents=True,exist_ok=True)
log = ROOT/'build/apt-relay.log'
log.parent.mkdir(parents=True,exist_ok=True)

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.scheme != 'http' or parsed.hostname not in ('deb.debian.org','security.debian.org','ftp.debian.org') or parsed.username or parsed.password or parsed.port not in (None,80):
            self.send_error(403); return
        upstream = urlunsplit(('https',parsed.hostname,parsed.path,parsed.query,''))
        if a.mirror:
            upstream = a.mirror + parsed.path + (('?' + parsed.query) if parsed.query else '')
        target = cache/hashlib.sha256(upstream.encode()).hexdigest()
        try:
            # InRelease is deliberately refreshed on every request.
            if not target.exists() or parsed.path.endswith(('/InRelease','/Release','/Release.gpg')):
                with urlopen(Request(upstream,headers={'User-Agent':'rk3288-debian-builder'}),timeout=90) as response:
                    with tempfile.NamedTemporaryFile(dir=cache,delete=False) as temp:
                        temporary = Path(temp.name)
                        shutil.copyfileobj(response,temp,1024*1024)
                temporary.replace(target)
            self.send_response(200)
            self.send_header('Content-Length',str(target.stat().st_size))
            self.send_header('Connection','close')
            self.end_headers()
            with target.open('rb') as f:shutil.copyfileobj(f,self.wfile,1024*1024)
            self.close_connection = True
        except HTTPError as error:
            self.send_error(error.code)
        except (OSError,ValueError) as error:
            self.log_message('Upstream failure: %s',type(error).__name__)
            try:self.send_error(502)
            except OSError:pass
    def log_message(self,fmt,*args):
        with log.open('a') as f:f.write((fmt%args)+'\n')

server = ThreadingHTTPServer(('127.0.0.1',0),Handler)
server.daemon_threads = True
thread = threading.Thread(target=server.serve_forever,daemon=True)
thread.start()
environment = dict(os.environ,APT_PROXY=f'http://127.0.0.1:{server.server_port}/')
print('Temporary Debian fetch relay:',environment['APT_PROXY'],flush=True)
try:
    result = subprocess.run(command,env=environment)
finally:
    server.shutdown();server.server_close();thread.join()
raise SystemExit(result.returncode)
