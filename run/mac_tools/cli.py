"""Small front end to the existing maintenance scripts and local tools."""
import argparse
import os
import sys

from . import services
from .services import RUN


def parser():
    p = argparse.ArgumentParser(prog='mac', description='Maintenance, file review and local dashboard')
    commands = p.add_subparsers(dest='cmd', metavar='COMMAND', required=True)
    def add(name, description):
        return commands.add_parser(name, help=description, description=description)
    add('audit', 'Check live configuration against dotfile standards')
    clean = add('clean', 'Preview cleanup targets and save a report. Never moves files.')
    clean.add_argument('--include', default='all', help='Comma-separated groups, e.g. chrome,dev-caches')
    update = add('update', 'Run the managed updater for apps, packages and extensions')
    update.add_argument('--no-cleanup', action='store_true', help='Skip optional cleanup and autoremove')
    add('health', 'Check CPU, memory, disk and battery')
    icons = add('icons', 'Reapply managed icons and refresh the Pictogram helper')
    icons.add_argument('--adobe', action='store_true', help='Also apply Adobe icons once (may affect patching)')
    add('backup', 'Check Time Machine destinations and last backup')
    add('network', 'Summarize network activity')
    doctor = add('doctor', 'Run a fresh audit, check links, caches, local Git work and background jobs')
    doctor.add_argument('--details', action='store_true', help='Include full standards and Johnny.Decimal results')
    add('organize', 'Preview suggestions, review staged files or undo a move')
    dash = add('dashboard', 'Open the local dashboard, starting it if needed')
    dash.add_argument('--serve', action='store_true', help='Run in foreground (also used by launchd)')
    cal = add('calendar', 'Show upcoming calendar events')
    cal.add_argument('--authorize', action='store_true', help='Request local Calendar access for live events')
    jobs = add('services', 'Manage background LaunchAgents for this account')
    jobs.add_argument('action', choices=['start','stop','restart','status'], default='status', nargs='?')
    jobs.add_argument('service', choices=services.NAMES, nargs='?')
    return p


def script(args):
    if args.cmd == 'audit':
        return ['.standards.sh', 'audit']
    if args.cmd == 'update':
        return ['maintain.sh', 'update'] + (['--no-cleanup'] if args.no_cleanup else [])
    if args.cmd == 'clean':
        return ['cleanup.sh', 'move', '--dry-run', '--include', args.include]
    if args.cmd == 'icons':
        return ['setup.sh', 'icons'] + (['--adobe'] if args.adobe else [])


def show(result):
    print(result['summary'])
    for label, value in result['rows']:
        print(f'  {label}  {value}')
    if result.get('note'):
        print(result['note'])
    return int(result['status'] in ('unknown', 'error'))


def main(argv):
    if argv[:1] == ['organize']:
        from . import organize
        return organize.main(argv[1:])
    args = parser().parse_args(argv or ['--help'])
    cmd = args.cmd
    task = script(args)
    if task:
        os.execv('/bin/bash', ['bash', str(RUN / task[0]), *task[1:]])
    if cmd == 'services':
        failures = 0
        for name in ([args.service] if args.service else services.NAMES):
            try:
                state = services.manage(name, args.action)
                print(f'{name}: {state}')
                if state.startswith('Failed'):
                    print(f'  Check {services.STATE / (name + ".log")}')
                    failures += 1
            except (RuntimeError, OSError, ValueError) as error:
                print(f'{name}: {error}', file=sys.stderr)
                failures += 1
        return int(bool(failures))
    if cmd == 'doctor':
        import health
        print('Checking configuration, storage and Git…', flush=True)
        report = health.collect()
        health.show(report, args.details)
        print('\nBackground jobs')
        failed = main(['services'])
        return int(bool(failed or report['issues']))
    if cmd == 'dashboard':
        from . import dashboard
        return dashboard.serve() if args.serve else dashboard.open_browser()
    if cmd == 'calendar':
        from . import calendar_events
        return show(calendar_events.authorize() if args.authorize else calendar_events.collect())
    from .metrics import COLLECTORS
    return show(COLLECTORS[cmd]())
