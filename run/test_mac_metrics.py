import datetime as dt
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'metrics', Path(__file__).parent / 'mac_tools/metrics.py')
metrics = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metrics)


class MetricsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        override = patch.object(metrics, 'HOME', self.home)
        override.start()
        self.addCleanup(override.stop)

    def test_storage_sizes_and_link_boundary(self):
        area = self.home / 'Personal/10-19 Test'
        cat = area / '11 Research'
        cat.mkdir(parents=True)
        (area / '21 Wrong').mkdir()
        (area / '13 Other').mkdir()
        (area / '12 Linked').symlink_to(self.home)
        result = metrics.storage()
        self.assertEqual(sorted(row[0] for row in result['rows']), ['11 Research', '13 Other'])
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([metrics.size(v) for v in result['sizes']], [r[1] for r in result['rows']])
        self.assertEqual(result['sizes'], sorted(result['sizes'], reverse=True))

    def test_missing_backends_never_look_healthy(self):
        with patch.object(metrics, 'run', return_value=None):
            for name, collector in metrics.COLLECTORS.items():
                with self.subTest(name=name):
                    r = collector()
                    self.assertEqual(r['status'], 'unknown')
                    json.dumps(r)
        self.assertFalse(list(self.home.iterdir()))

    def test_health_uses_second_cpu_sample_and_excludes_file_cache(self):
        readings = ['CPU usage: 66% idle\nCPU usage: 90.5% idle',
                    'page size of 16384\nPages wired down: 4.\nAnonymous pages: 9.\n'
                    'Pages occupied by compressor: 2.\nFile-backed pages: 3.', str(30 * 16384),
                    "Now drawing from 'Battery Power'\n -Battery 11%; discharging; 1:20", '1']
        with patch.object(metrics, 'run', side_effect=readings):
            result = metrics.health()
        self.assertEqual(result['status'], 'warn')
        self.assertIn('Low battery', result['summary'])
        self.assertEqual([g['percent'] for g in result['gauges']], [10, 50, result['percent'], 11])

    def test_network_does_not_double_count_link_and_ip(self):
        with patch.object(metrics, 'run', return_value=(
                'en0 1500 <Link#13> aa:bb:cc 60 0 5300 50 0 4400 0\n'
                'en0 1500 127.0.0.0 127.0.0.1 60 - 5300 50 - 4400 -')):
            self.assertEqual(metrics.counters('en0'), (5300, 4400))
        with patch.object(metrics, 'run', return_value='utun1 1400 <Link#17> 60 0 4 50 0 6 0'):
            self.assertEqual(metrics.counters('utun1'), (4, 6))

    def test_backup_handles_empty_and_stale_destinations(self):
        with patch.object(metrics, 'run', return_value='tmutil: No destinations configured.') as run:
            self.assertEqual(metrics.backup()['status'], 'warn')
            run.assert_called_once_with('tmutil', 'destinationinfo')
        with patch.object(metrics, 'run', side_effect=[
                'Name : Test\nKind          : Local', 'Running = 0;', '2020-11-12-065501']):
            result = metrics.backup()
        self.assertEqual(result['status'], 'warn')
        self.assertIn(['Last backup', '2020-11-12 06:55'], result['rows'])

    def test_brew_versions_and_malformed_inventory(self):
        data = {'formulae': [dict(name='a', installed_versions=['0', '1'], current_version='2')],
                'casks': [dict(name='b', installed_versions=['3'], current_version='4')]}
        with patch.object(metrics, 'run', return_value=json.dumps(data)):
            self.assertEqual(metrics.brew()['rows'], [['a', '1 → 2'], ['b', '3 → 4']])
        with patch.object(metrics, 'run', return_value='{}'):
            self.assertEqual(metrics.brew()['status'], 'unknown')

    def test_git_does_not_report_inaccessible_as_clean(self):
        (self.home / 'Developer/example/.git').mkdir(parents=True)
        with patch.object(metrics, 'run', side_effect=['', None]):
            result = metrics.git()
            self.assertEqual(result['status'], 'warn')
            self.assertIn('example', result['note'])

    def create_db(self, name):
        path = self.home / name
        path.parent.mkdir()
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        db.execute('pragma journal_mode=wal')
        return db

    def test_photos_includes_live_wal_but_excludes_video_and_virtual_copies(self):
        db = self.create_db('Lightroom/Catalog.lrcat')
        db.executescript("""
            CREATE TABLE AgLibraryImport(id_local INTEGER, importDate TEXT);
            CREATE TABLE AgLibraryImportImage("import" INTEGER, image INTEGER);
            CREATE TABLE Adobe_images(id_local INTEGER, masterImage INTEGER, fileFormat TEXT);
            INSERT INTO AgLibraryImport VALUES (1, datetime('now')), (2,'2020-03-02T12:00:00+00:00');
            INSERT INTO AgLibraryImportImage VALUES (1,10), (1,11), (1,12), (2,13);
            INSERT INTO Adobe_images VALUES (10,NULL,'RAW'), (11,NULL,'VIDEO'), (12,10,'RAW'), (13,NULL,'JPG');
        """)
        r = metrics.photos()
        self.assertEqual(r['summary'], '1 in 30 days')
        self.assertEqual(r['rows'][0], [dt.date.today().isoformat(), '1'])
        self.assertEqual(len(r['rows']), 2)
        with self.assertRaises(sqlite3.OperationalError):
            metrics.query(self.home / 'Lightroom/Catalog.lrcat', 'DELETE FROM Adobe_images')

    def test_papers_excludes_group_items_trash_and_attachments(self):
        db = self.create_db('Zotero/zotero.sqlite')
        db.executescript("""
            CREATE TABLE items(itemID, libraryID, itemTypeID, dateAdded);
            CREATE TABLE libraries(libraryID, type);
            CREATE TABLE itemTypes(itemTypeID, typeName);
            CREATE TABLE itemData(itemID, fieldID, valueID);
            CREATE TABLE fields(fieldID, fieldName);
            CREATE TABLE itemDataValues(valueID, value);
            CREATE TABLE deletedItems(itemID);
            INSERT INTO libraries VALUES (1,'user'),(2,'group');
            INSERT INTO fields VALUES (1,'title');
            INSERT INTO itemTypes VALUES (1,'conferencePaper'), (2,'attachment');
            INSERT INTO itemDataValues VALUES (1,'<i>Test</i>  paper');
            INSERT INTO deletedItems VALUES (2);
            INSERT INTO items VALUES (1,1,1,'2025-01-01'),(2,1,1,'2025-01-01'),
                                     (3,2,1,'2025-01-01'),(4,1,2,'2025-01-01');
            INSERT INTO itemData VALUES (1,1,1),(2,1,1),(3,1,1),(4,1,1);
        """)
        self.assertEqual([r[0] for r in metrics.papers()['rows']], ['Test paper'])


if __name__ == '__main__':
    unittest.main()
