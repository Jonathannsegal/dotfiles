"""Read-only Mac status for both the terminal and the loopback dashboard."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing

HOME = Path.home()
ROOT = Path(__file__).resolve().parents[2]
ENV = dict(os.environ, PATH='/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
           LC_ALL='C', HOMEBREW_NO_AUTO_UPDATE='1', HOMEBREW_NO_ANALYTICS='1',
           GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1')


def run(*args, timeout=4):
    """Return output or None. Never present command errors as normal results."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, errors='replace',
                           env=ENV, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.stdout.strip() if p.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def card(summary, rows=(), note='', status='ok', **extra):
    return dict(summary=summary, rows=list(rows), note=note, status=status, **extra)


def unavailable(note):
    return card('Unavailable', note=note, status='unknown')


def size(n):
    for unit in ['B', 'KiB', 'MiB', 'GiB', 'TiB']:
        if n < 1024 or unit == 'TiB':
            return f'{n:.0f} {unit}' if unit == 'B' or n >= 100 else f'{n:.1f} {unit}'
        n /= 1024


def health():
    disk = shutil.disk_usage(HOME)
    used = round(100 * (1 - disk.free / disk.total))
    top = run('top', '-l', '2', '-n', '0', '-s', '1') or ''
    idle = re.findall(r'([\d.]+)% idle', top)
    cpu = round(100 - float(idle[-1])) if idle else None
    # Exclude file-backed cache pages from this approximation of app + wired
    # + compressed memory. top's PhysMem "used" includes much of the file cache.
    vm = run('vm_stat') or ''
    pages = dict(re.findall(r'^([\w ]+):\s+(\d+)', vm, re.M))
    page = re.search(r'page size of (\d+)', vm)
    fields = ('Anonymous pages', 'Pages wired down', 'Pages occupied by compressor')
    total = int(run('sysctl', '-n', 'hw.memsize') or 0)
    memory, ram = None, None
    if total and page and all(k in pages for k in fields):
        ram = sum(int(pages[k]) for k in fields) * int(page[1])
        memory = min(100, round(100 * ram / total))
    pm = run('pmset', '-g', 'batt') or ''
    source = re.search(r"drawing from '([^']+)'", pm)
    charge = re.search(r'(\d+)%;\s*([^;\n]+)', pm)
    battery = int(charge[1]) if charge else None
    gauges = []

    def gauge(label, percent, note, value=None):
        gauges.append(dict(label=label, percent=percent, note=note,
                           value=value or ('—' if percent is None else f'{percent}%')))

    gauge('CPU', cpu, f'{os.cpu_count()} logical cores')
    gauge('Memory', memory, f'{size(total)} installed' if total else 'Unknown',
          size(ram) if ram is not None else None)
    gauge('Disk', used, f'{size(disk.free)} free')
    gauge('Battery', battery, source[1] if source else 'Unknown')
    warnings = []
    if disk.free < 30 * 2**30:
        warnings.append('Less than 30 GiB free')
    if battery is not None and battery <= 15 and 'discharging' in charge[2]:
        warnings.append('Low battery')
    pressure = {'1': 'Normal', '2': 'Warning', '4': 'Critical'}.get(
        run('sysctl', '-n', 'kern.memorystatus_vm_pressure_level'), 'Unknown')
    if pressure in ('Warning', 'Critical'):
        warnings.append('Memory pressure')
    partial = cpu is None or memory is None or not pm or pressure == 'Unknown'
    rows = [[g['label'], f"{g['value']} · {g['note']}"] for g in gauges]
    rows += [['Memory pressure', pressure], ['Load average', ' / '.join(f'{v:.2f}' for v in os.getloadavg())]]
    return card(' · '.join(warnings) or ('Partial readings' if partial else 'System resources'), rows,
                'Memory estimates include anonymous, wired and compressed pages.',
                'warn' if warnings else 'unknown' if partial else 'ok', gauges=gauges, percent=used)


def counters(interface):
    text = run('netstat', '-ibn', '-I', interface) or ''
    for line in text.splitlines():
        fields = line.split()
        # Only the link row. Per-address rows repeat the interface counters.
        if len(fields) >= 10 and fields[0] == interface and fields[2].startswith('<Link#'):
            if fields[-5].isdigit() and fields[-2].isdigit():
                return int(fields[-5]), int(fields[-2])
    return None


def network():
    route = run('route', '-n', 'get', 'default') or run('route', '-n', 'get', '-inet6', 'default') or ''
    match = re.search(r'interface:\s*([\w.]+)', route)
    if not match:
        return unavailable('No default route detected.')
    interface = match[1]
    first = counters(interface)
    if not first:
        return unavailable(f'No counters for {interface}.')
    start = time.monotonic()
    time.sleep(0.5)
    last = counters(interface)
    elapsed = time.monotonic() - start
    if last is None or any(b < a for a, b in zip(first, last)):
        return unavailable('Network changed during sampling.')
    down, up = [size((b - a) / elapsed) + '/s' for a, b in zip(first, last)]
    rows = [['Receiving', down], ['Sending', up], ['Received', size(last[0])], ['Sent', size(last[1])]]
    tcp = run('netstat', '-an', '-p', 'tcp')
    note = 'Rates sampled over half a second. Totals since interface reset.'
    if tcp and 'Proto' in tcp:
        rows.append(['Established TCP sockets', str(tcp.count('ESTABLISHED'))])
        note += ' TCP covers all interfaces.'
    return card(f'Default interface · {interface}', rows, note)


def backup():
    info = run('tmutil', 'destinationinfo')
    if info and 'No destinations configured' in info:
        return card('No destination', [['Time Machine', 'Not configured']],
                    'Choose a disk in System Settings → General → Time Machine.', 'warn')
    kinds = re.findall(r'^Kind\s*:\s*(.+)', info or '', re.M)
    if not kinds:
        return unavailable('Time Machine destinations could not be checked.')
    state = run('tmutil', 'status') or ''
    running = re.search(r'Running = ([01]);', state)
    phase = 'In progress' if running and running[1] == '1' else 'Idle' if running else 'Unknown'
    rows = [['Time Machine', phase], ['Destinations', ', '.join(kinds)]]
    # Do not use -m, which requests mounting unavailable destinations.
    latest = run('tmutil', 'latestbackup', '-t', timeout=5) or ''
    stamp = re.search(r'\b(\d{4}-\d\d-\d\d-\d{6})\b', latest)
    if not stamp:
        return card('Last backup unknown', rows, 'Check the backup disk and terminal permissions.', 'unknown')
    when = dt.datetime.strptime(stamp[1], '%Y-%m-%d-%H%M%S')
    age = (dt.date.today() - when.date()).days
    rows.append(['Last backup', when.strftime('%Y-%m-%d %H:%M')])
    label = 'Today' if age == 0 else 'Yesterday' if age == 1 else f'{age} days ago'
    return card(label, rows, 'Latest Time Machine backup.', 'warn' if age > 7 else 'ok')


def storage():
    root = HOME / 'Personal'
    categories = []
    partial = False
    try:
        for area in root.iterdir():
            if area.is_symlink() or not re.match(r'^(?P<tens>\d)0-(?P=tens)9 ', area.name) or not area.is_dir():
                continue
            try:
                categories += [p for p in area.iterdir() if re.match(r'^\d\d ', p.name)
                               and p.name[0] == area.name[0] and not p.is_symlink() and p.is_dir()]
            except OSError:
                partial = True
    except OSError:
        return unavailable('Cannot open ~/Personal.')
    if not categories:
        return unavailable('No local Johnny.Decimal categories found in ~/Personal.')
    # du defaults to physical blocks and never follows symlinks. -x keeps
    # mounted volumes out. Ignore unexpected paths from malformed output.
    try:
        p = subprocess.run(['du', '-skx', *sorted(categories)], capture_output=True, text=True,
                           errors='replace', timeout=12, env=ENV)
    except (OSError, subprocess.TimeoutExpired):
        return unavailable('Could not measure ~/Personal within 12 seconds.')
    totals = []
    for line in p.stdout.splitlines():
        n, _, path = line.partition('\t')
        if n.isdigit() and Path(path) in categories:
            totals.append((int(n) * 1024, Path(path).name))
    if not totals:
        return unavailable('No category totals available.')
    partial = partial or bool(p.returncode) or len(totals) != len(categories)
    totals.sort(reverse=True)
    sizes = [n for n, _ in totals]
    return card(('≥ ' if partial else '') + size(sum(sizes)),
                [[name, size(n)] for n, name in totals],
                ('Partial totals. ' if partial else '') + 'Local blocks in ~/Personal. Linked folders excluded.',
                'warn' if partial else 'ok', sizes=sizes)


def git():
    repos = [ROOT]
    missing = []
    checked = 0
    try:
        repos += sorted(p for p in (HOME / 'Developer').iterdir()
                        if not p.is_symlink() and (p / '.git').exists())
    except OSError:
        missing.append('~/Developer')
    rows = []
    deadline = time.monotonic() + 10
    for repo in repos:
        remaining = deadline - time.monotonic()
        result = None
        if remaining > 0:
            result = run('git', '-C', str(repo), '-c', 'core.fsmonitor=false',
                         'status', '--porcelain=v1', '--untracked-files=normal',
                         timeout=min(remaining, 4))
        if result is None:
            missing.append(repo.name)
            continue
        checked += 1
        if result:
            n = len(result.splitlines())
            rows.append([repo.name, f'{n} change' + ('s' if n != 1 else '')])
    n = len(rows)
    note = 'Local changes in dotfiles and ~/Developer, including untracked items.'
    if missing:
        note = 'Unchecked · ' + ', '.join(missing)
    if not checked:
        return unavailable(note)
    return card(f'{n} with changes' if n else 'Incomplete check' if missing else f'All {len(repos)} clean',
                rows, note, 'warn' if missing else 'ok')


def brew():
    raw = run('brew', 'outdated', '--json=v2', timeout=12)
    try:
        data = json.loads(raw or '')
        rows = [[p['name'], f"{p['installed_versions'][-1]} → {p['current_version']}"]
                for p in data['formulae'] + data['casks']]
    except (ValueError, KeyError, TypeError, IndexError):
        return unavailable('Homebrew could not check versions. Run brew outdated for details.')
    n = len(rows)
    return card(f'{n} update' + ('s' if n != 1 else '') if n else 'Up to date', rows,
                'Installed formulae and casks against local Homebrew metadata.')


def query(path, sql):
    """A short read transaction. Include live WAL rows, avoid creating sidecars
    on closed databases, and never copy a catalog or read attachments."""
    uri = path.as_uri() + '?mode=ro'
    if not Path(str(path) + '-wal').exists():
        uri += '&immutable=1'
    with closing(sqlite3.connect(uri, uri=True, timeout=0.25)) as db:
        deadline = time.monotonic() + 3
        db.set_progress_handler(lambda: time.monotonic() > deadline, 5000)
        db.execute('PRAGMA trusted_schema=OFF')
        return db.execute(sql).fetchall()


def papers():
    try:
        records = query(HOME / 'Zotero/zotero.sqlite', """
            SELECT v.value, date(i.dateAdded,'localtime')
              FROM items i JOIN libraries l USING(libraryID)
              JOIN itemTypes t USING(itemTypeID)
              JOIN itemData d USING(itemID)
              JOIN fields f USING(fieldID)
              JOIN itemDataValues v USING(valueID)
             WHERE l.type='user' AND f.fieldName='title'
               AND t.typeName IN ('conferencePaper','journalArticle','preprint','thesis','report','manuscript')
               AND NOT EXISTS (SELECT 1 FROM deletedItems x WHERE x.itemID=i.itemID)
             ORDER BY i.dateAdded DESC, i.itemID DESC LIMIT 5
        """)
    except (OSError, sqlite3.Error):
        return unavailable('Cannot read ~/Zotero/zotero.sqlite. Check its location or try again later.')
    rows = [[' '.join(re.sub(r'<[^>]+>', '', title).split()), date] for title, date in records]
    return card('Latest additions' if rows else 'No papers yet', rows, 'Zotero personal library · date added')


def photos():
    try:
        records = query(HOME / 'Lightroom/Catalog.lrcat', """
            SELECT date(i.importDate,'localtime') day, count(*)
              FROM AgLibraryImport i
              JOIN AgLibraryImportImage m ON m."import"=i.id_local
              JOIN Adobe_images a ON a.id_local=m.image
             WHERE a.masterImage IS NULL AND a.fileFormat <> 'VIDEO'
               AND date(i.importDate) IS NOT NULL
             GROUP BY day ORDER BY day DESC
        """)
    except (OSError, sqlite3.Error):
        return unavailable('Cannot read ~/Lightroom/Catalog.lrcat. Check its location or try again later.')
    today = dt.date.today()
    n = sum(count for day, count in records if 0 <= (today - dt.date.fromisoformat(day)).days < 30)
    rows = [[day, f'{count:,}'] for day, count in records[:5]]
    return card(f'{n:,} in 30 days', rows, 'Lightroom Classic · original photos still cataloged, by import day.')


COLLECTORS = {'health': health, 'network': network, 'backup': backup, 'storage': storage,
              'git': git, 'brew': brew, 'papers': papers, 'photos': photos}
