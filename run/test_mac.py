"""Exercise CLI routing, daemon lifecycle and the private dashboard API."""
import contextlib
from http.client import HTTPConnection
import io
import json
import plistlib
import subprocess
from threading import Thread, Event
import unittest
from unittest.mock import patch

if __package__:
    from .mac_tools import cli, dashboard, services
else:
    from mac_tools import cli, dashboard, services


class CommandTests(unittest.TestCase):
    def test_command_routes(self):
        for command, args in [
            ('audit', ['.standards.sh', 'audit']),
            ('icons', ['setup.sh', 'icons']),
            ('update', ['maintain.sh', 'update']),
            ('update --no-cleanup', ['maintain.sh', 'update', '--no-cleanup']),
            ('clean', ['cleanup.sh', 'move', '--dry-run', '--include', 'all']),
            ('clean --include chrome', ['cleanup.sh', 'move', '--dry-run', '--include', 'chrome']),
        ]:
            with self.subTest(command=command):
                self.assertEqual(cli.script(cli.parser().parse_args(command.split())), args)

    def test_clean_rejects_apply(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit), patch.object(cli.os, 'execv') as run:
            cli.main(['clean', '--apply'])
        run.assert_not_called()

    def test_jobs(self):
        for name, action in [('organizer', ['organize', '--watch']), ('dashboard', ['dashboard', '--serve'])]:
            doc = plistlib.loads(services.plist(name))
            self.assertEqual(doc['ProgramArguments'], [str(services.RUN / 'mac'), *action])
            self.assertIn('keep\t' + doc['Label'] + '\t',
                          (services.RUN.parent / 'macos/launchagents.tsv').read_text())
            self.assertEqual('StartInterval' in doc, name == 'organizer')
            self.assertTrue(doc['RunAtLoad'])

    def test_status_recognizes_launchd_states(self):
        for text, expected in [('state = running', 'Running'), ('last exit code = (never exited)', 'Starting'),
                               ('last exit code = 0', 'Scheduled'), ('last exit code = 1', 'Failed (exit 1)')]:
            with patch.object(services, 'launch', return_value=subprocess.CompletedProcess([], 0, text)):
                self.assertEqual(services.status('organizer'), expected)

    def test_audit_parser(self):
        with patch.object(dashboard.subprocess, 'run', return_value=subprocess.CompletedProcess(
                [], 1, '=== Apps ===\nVIOLATION\tReview package\n=== Settings ===\nDIFF\tFinder\tWidth')):
            self.assertEqual(dashboard.drift()['rows'], [['Review package','Apps'], ['Finder · Width','Settings']])


class DashboardTests(unittest.TestCase):
    def test_snapshot_bounded_and_isolated(self):
        wait = Event()
        cache = dashboard.Snapshot()
        def slow():
            wait.wait(timeout=2)
            return {'summary': 'Ready'}
        with patch.dict(dashboard.TTL, {'one': 60, 'two': 60}, clear=True), \
                patch.dict(dashboard.COLLECTORS, {'one': slow, 'two': lambda: 1/0}), \
                contextlib.redirect_stderr(io.StringIO()):
            cache.read()
            self.assertIn('one', cache.read(refresh=True)['busy'])
            wait.set()
            cache.pool.shutdown()
            result = cache.read()
        self.assertEqual(result['cards']['one']['summary'], 'Ready')
        self.assertEqual(result['cards']['two']['status'], 'unknown')
        self.assertEqual(result['busy'], [])

    def test_private_endpoints(self):
        with dashboard.ThreadingHTTPServer((dashboard.HOST, 0), dashboard.Handler) as server:
            server.key = 'sample'
            server.snapshot = dashboard.Snapshot()
            self.addCleanup(server.snapshot.pool.shutdown)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def get(path, **headers):
                conn = HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request('GET', path, headers=headers)
                    response = conn.getresponse()
                    return response.status, response.read()
                finally:
                    conn.close()
            try:
                self.assertEqual(get('/')[0], 200)
                self.assertEqual(get('/api')[0], 401)
                self.assertEqual(get('/api', Authorization='Bearer invalid')[0], 401)
                self.assertEqual(get('/api', Host='other.com')[0], 403)
                self.assertEqual(get('/api', Origin='https://other.com')[0], 403)
                self.assertEqual(get('/../services.py')[0], 404)
                with patch.object(server.snapshot, 'read', return_value={'cards':{}}):
                    status, body = get('/api', Authorization='Bearer sample')
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)['cards'], {})
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == '__main__':
    unittest.main()
