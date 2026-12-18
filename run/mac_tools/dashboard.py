"""Read-only dashboard. Serve bundled files and authenticated, bounded status reads."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from threading import Lock
import time

from . import calendar_events, metrics, organize, services

HOST, PORT = '127.0.0.1', 8765
WEB = Path(__file__).with_name('web')
KEY = services.STATE / 'dashboard.key'
ASSETS = {'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
          '/app.js': ('app.js', 'text/javascript'), '/mark.svg': ('mark.svg', 'image/svg+xml')}


def drift():
    """Use the same parallel audit as mac audit, without running cleanup."""
    result = subprocess.run(['/bin/bash', services.RUN / '.standards.sh', 'audit'],
                            env=metrics.ENV, timeout=150, text=True, errors='replace',
                            stdin=subprocess.DEVNULL, capture_output=True)
    rows = []
    section = 'Audit'
    for line in result.stdout.splitlines():
        if line.startswith('=== '):
            section = line.strip('= ')
        if line.startswith(('DIFF\t', 'VIOLATION\t', 'ERROR\t')):
            msg = line.split('\t', 1)[1]
            if msg.startswith('startup/background item needs decision:'):
                msg = msg.split('\t')[2] if msg.count('\t') >= 2 else msg
            rows.append([msg.replace('\t', ' · '), section])
    if result.returncode and not rows:
        return metrics.unavailable('Run mac audit to see the error.')
    return metrics.card(f'{len(rows)} to review' if rows else 'No drift', rows,
                        'Strict dotfile standards · mac audit', 'warn' if rows else 'ok')


def review():
    data = organize.stats()
    job = services.status('organizer')
    ok = job in ('Scheduled', 'Running') and data['watch']
    note = 'New files from Desktop and Downloads · mac organize'
    if not ok:
        note = 'Check mac services status and the organizer log.'
    return metrics.card(f"{data['pending']} in review",
                        [['Organizer', job], ['Camera files staged to date', str(data['camera'])]],
                        note, 'ok' if ok else 'warn')


COLLECTORS = dict(metrics.COLLECTORS, calendar=calendar_events.collect, drift=drift, review=review)
TTL = dict(health=15, network=15, review=60, git=120, backup=300, calendar=300,
           papers=300, photos=300, storage=900, drift=900, brew=3600)


class Snapshot:
    """One in-flight task per metric across browser tabs. No scheduled work when idle."""
    def __init__(self):
        self.lock = Lock()
        self.pool = ThreadPoolExecutor(max_workers=6)
        self.items = {}
        self.busy = set()

    def update(self, name):
        try:
            item = COLLECTORS[name]()
        except Exception as exc:
            # One unreadable source should never break the other panels.
            print(f'{name}: {type(exc).__name__}', file=sys.stderr)
            item = metrics.unavailable('Check permissions or try refreshing.')
        with self.lock:
            self.items[name] = dict(item, checked=time.time())
            self.busy.remove(name)

    def read(self, refresh=False):
        with self.lock:
            now = time.time()
            for name, ttl in TTL.items():
                elapsed = now - self.items.get(name, {}).get('checked', 0)
                if name not in self.busy and (elapsed < 0 or elapsed >= (5 if refresh else ttl)):
                    self.busy.add(name)
                    self.pool.submit(self.update, name)
            return dict(cards=self.items.copy(), busy=sorted(self.busy))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data=b'', mime='text/plain'):
        self.send_response(code)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        host = f'{HOST}:{self.server.server_port}'
        if self.headers.get('Host') != host or self.headers.get('Origin') not in (None, 'http://' + host):
            return self.reply(403)
        if self.path in ASSETS:
            file, mime = ASSETS[self.path]
            return self.reply(200, (WEB / file).read_bytes(), mime)
        if self.path == '/ready':
            return self.reply(200, sha256(self.server.key.encode()).hexdigest().encode())
        if self.path != '/api':
            return self.reply(404)
        bearer = self.headers.get('Authorization', '').encode()
        if not secrets.compare_digest(bearer, b'Bearer ' + self.server.key.encode()):
            return self.reply(401)
        data = self.server.snapshot.read(self.headers.get('X-Refresh') == '1')
        self.reply(200, json.dumps(data).encode(), 'application/json')


def serve():
    services.STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ThreadingHTTPServer((HOST, PORT), Handler) as server:
        server.key = secrets.token_urlsafe(32)
        server.snapshot = Snapshot()
        with tempfile.NamedTemporaryFile('w', dir=KEY.parent, delete=False) as f:
            f.write(server.key)
        Path(f.name).replace(KEY)
        try:
            server.serve_forever()
        finally:
            server.snapshot.pool.shutdown(cancel_futures=True)


def open_browser():
    services.manage('dashboard', 'start')
    for _ in range(200):
        conn = HTTPConnection(HOST, PORT, timeout=0.5)
        try:
            key = KEY.read_text()
            conn.request('GET', '/ready')
            response = conn.getresponse()
            if response.status == 200 and response.read(65) == sha256(key.encode()).hexdigest().encode():
                break
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(0.15)
    else:
        raise RuntimeError(f'Cannot reach dashboard on {HOST}:{PORT}. Check {services.STATE / "dashboard.log"}')
    # Fragments never reach the HTTP server. JS removes this one immediately.
    return subprocess.call(['/usr/bin/open', f'http://{HOST}:{PORT}/#{key}'])
