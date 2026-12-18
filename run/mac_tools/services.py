"""Per-user services. Only manage our two launchd labels and plists."""
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import time

RUN = Path(__file__).resolve().parents[1]
STATE = Path.home() / 'Library/Application Support/mac-tools'
AGENTS = Path.home() / 'Library/LaunchAgents'
NAMES = ('organizer', 'dashboard')
DOMAIN = f'gui/{os.getuid()}'
PATH = '/opt/homebrew/opt/python@3.14/libexec/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'


def label(name):
    if name not in NAMES:
        raise ValueError('Unknown service')
    return 'com.jsegal.mac-' + name


def plist(name):
    args = ['organize', '--watch'] if name == 'organizer' else ['dashboard', '--serve']
    job = dict(Label=label(name), ProgramArguments=[str(RUN / 'mac'), *args],
               EnvironmentVariables=dict(PATH=PATH, PYTHONDONTWRITEBYTECODE='1',
                                         HOMEBREW_NO_AUTO_UPDATE='1', NODE_NO_WARNINGS='1'),
               RunAtLoad=True, ProcessType='Background', Umask=0o077,
               StandardErrorPath=str(STATE / f'{name}.log'))
    if name == 'organizer':
        job['StartInterval'] = 120
    else:
        job['KeepAlive'] = dict(SuccessfulExit=False)
        job['ThrottleInterval'] = 30
    return plistlib.dumps(job)


def launch(*args, check=True):
    result = subprocess.run(['/bin/launchctl', *args], capture_output=True, text=True, timeout=20)
    if check and result.returncode:
        raise RuntimeError(result.stderr.strip() or f'launchctl {args[0]} failed')
    return result


def status(name):
    job = launch('print', f'{DOMAIN}/{label(name)}', check=False)
    if job.returncode:
        return 'Stopped'
    if 'state = running' in job.stdout:
        return 'Running'
    code = re.search(r'last exit code = (-?\d+)', job.stdout)
    if 'last exit code = (never exited)' in job.stdout:
        return 'Starting'
    if code and code[1] != '0':
        return f'Failed (exit {code[1]})'
    return 'Scheduled' if name == 'organizer' else 'Waiting'


def manage(name, action):
    path = AGENTS / (label(name) + '.plist')
    target = f'{DOMAIN}/{label(name)}'
    if action == 'status':
        return status(name)
    if path.is_symlink() or (path.exists() and plistlib.loads(path.read_bytes()).get('Label') != label(name)):
        raise RuntimeError(f'Refusing to replace unrelated file at {path}')
    active = status(name) != 'Stopped'
    if action == 'stop':
        if active:
            launch('bootout', target)
        path.unlink(missing_ok=True)
        return 'Stopped'
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    content = plist(name)
    if action == 'start' and active and path.exists() and path.read_bytes() == content:
        return status(name)
    if name == 'organizer':
        result = subprocess.run([sys.executable, str(RUN / 'mac'), 'organize', '--init'])
        if result.returncode:
            raise RuntimeError('Could not baseline existing files. Check Desktop and Downloads permissions.')
    if active:
        launch('bootout', target)
    with tempfile.NamedTemporaryFile(dir=AGENTS, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)
    # bootout may return before launchd has released the old label.
    for i in range(6):
        if not launch('bootstrap', DOMAIN, str(path), check=i == 5).returncode:
            break
        time.sleep(0.3)
    return status(name)
