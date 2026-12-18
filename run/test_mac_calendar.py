import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'calendar_events', Path(__file__).parent / 'mac_tools/calendar_events.py')
calendar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(calendar)


class CalendarTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        override = patch.object(calendar, 'APP', self.home / 'test.app')
        override.start()
        self.addCleanup(override.stop)

    def test_only_explicit_setup_requests_access(self):
        def fake_open(args, **kwargs):
            outfile = args[args.index('--stdout') + 1]
            outfile.write_text(json.dumps({'status': 'ok', 'total': 1, 'rows': [['Seminar', 'Mon']]}))

        with patch.object(calendar.subprocess, 'run', side_effect=fake_open) as invoke, \
                patch.object(calendar, '_build', side_effect=calendar.APP.mkdir) as build:
            self.assertEqual(calendar.collect()['status'], 'unknown')
            build.assert_not_called()
            invoke.assert_not_called()
            self.assertEqual(calendar.authorize()['summary'], '1 event')
            self.assertIn('--authorize', invoke.call_args.args[0])
            self.assertEqual(calendar.collect()['rows'], [['Seminar', 'Mon']])
            self.assertNotIn('--authorize', invoke.call_args.args[0])
            self.assertFalse(invoke.call_args.args[0][-2].exists())
            build.assert_called_once_with()

    def test_denial_or_failed_helper_cannot_return_empty_success(self):
        calendar.APP.mkdir()
        with patch.object(calendar, '_read', return_value={'status': 'denied'}):
            self.assertEqual(calendar.collect()['status'], 'warn')
        with patch.object(calendar, '_read', side_effect=subprocess.TimeoutExpired('open', 1)):
            self.assertEqual(calendar.collect()['status'], 'error')

    def test_live_empty_calendar(self):
        calendar.APP.mkdir()
        with patch.object(calendar, '_read', return_value={'status': 'ok', 'total': 0, 'rows': []}):
            self.assertEqual(calendar.collect()['summary'], '0 events')


if __name__ == '__main__':
    unittest.main()
