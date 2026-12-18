"""Read upcoming Apple Calendar events via the local EventKit helper."""
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile

APP = Path.home() / 'Library/Application Support/mac-tools/Mac Calendar Feed.app'
SOURCE = Path(__file__).with_name('CalendarFeed.swift')


def _build():
    """Build once. Keeping the signed app stable preserves its macOS privacy identity."""
    APP.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=APP.parent) as tmp:
        app = Path(tmp) / APP.name
        binary = app / 'Contents/MacOS/CalendarFeed'
        binary.parent.mkdir(parents=True)
        info = dict(
            CFBundleExecutable=binary.name, CFBundleName=APP.stem,
            CFBundleIdentifier='com.jsegal.mac.calendar-feed',
            CFBundlePackageType='APPL', CFBundleVersion='1', LSUIElement=True,
            NSCalendarsFullAccessUsageDescription=(
                'Show upcoming event titles and times on your local Mac dashboard. '
                'This helper never edits your events.'
            ),
        )
        (app / 'Contents/Info.plist').write_bytes(plistlib.dumps(info))
        subprocess.run(['/usr/bin/swiftc', '-parse-as-library', SOURCE, '-o', binary],
                       check=True, timeout=120, capture_output=True)
        subprocess.run(['/usr/bin/codesign', '--sign', '-', '--force', app],
                       check=True, timeout=15, capture_output=True)
        app.rename(APP)


def _read(prompt):
    # LaunchServices attributes the user's grant to this app across CLI and agent runs.
    # The output exists only in a private temporary directory during this call.
    with tempfile.TemporaryDirectory() as tmp:
        feed = Path(tmp) / 'events.json'
        feed.touch(mode=0o600)
        args = ['/usr/bin/open', '-n', '-W', '-g', '--stdout', feed, APP]
        if prompt:
            args += ['--args', '--authorize']
        subprocess.run(args, timeout=120 if prompt else 12, check=True, capture_output=True)
        return json.loads(feed.read_bytes())


def _report(prompt):
    try:
        if prompt and not APP.exists():
            _build()
        data = _read(prompt) if APP.exists() else {'status': 'unconfigured'}
        status = data['status']
        if status == 'unconfigured':
            return dict(summary='Connect Calendar', status='unknown', rows=[],
                        note='Run mac calendar --authorize to show events here.')
        if status == 'denied':
            return dict(summary='Calendar access disabled', status='warn', rows=[],
                        note='Allow Mac Calendar Feed in System Settings → Privacy & Security → Calendars.')
        if status == 'unsupported':
            return dict(summary='Calendar unavailable', status='unknown', rows=[],
                        note='The calendar helper requires macOS 14 or later.')
        if status != 'ok':
            raise ValueError('Unexpected calendar status')
        count = data['total']
        note = 'Apple Calendar · Next 7 days'
        if count > len(data['rows']):
            note += f" · Showing first {len(data['rows'])}"
        return dict(summary=f"{count} event{'s' if count != 1 else ''}", status='ok',
                    rows=data['rows'], note=note)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        return dict(summary='Calendar unavailable', status='error', rows=[],
                    note='Check Xcode Command Line Tools and run mac calendar --authorize.')


def authorize():
    """Only this explicit command can request access or build the app."""
    return _report(True)


def collect():
    return _report(False)
