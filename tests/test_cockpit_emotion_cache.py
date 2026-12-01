"""Private cache is a performance hint, never trusted market evidence."""
import importlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    module = importlib.import_module('data_sources.cockpit_emotion_cache')
except ModuleNotFoundError:
    module = None


class CacheTest(unittest.TestCase):
    def test_all_64_protected_entries_skip_new_write_without_changing_ttl(self):
        for n in range(64):
            key=dict(self.key,n=n);self.cache.put(key,{'rows':[n]},now=100,ttl=60);self.cache.protect(key)
        self.cache.put(dict(self.key,new=True),{'rows':[999]},now=110,ttl=60)
        self.assertEqual(len(list(self.root.glob('*.json'))),64)
        self.assertIsNone(self.cache.get(dict(self.key,new=True),now=115,ttl=60))
        for n in range(64):
            key=dict(self.key,n=n)
            self.assertEqual(self.cache.get(key,now=159,ttl=60),{'rows':[n]})
            self.assertIsNone(self.cache.get(key,now=160,ttl=60))

    def test_protected_active_evidence_survives_full_64_entry_scan_without_extending_ttl(self):
        essential=[dict(self.key,n=n) for n in range(20)]
        for key in essential:self.cache.put(key, {'rows':[1]}, now=100, ttl=60)
        for n in range(44):self.cache.put(dict(self.key,latest=n), {'rows':[n]}, now=100, ttl=60)
        for iteration in range(4):
            cache=module.ComponentCache(self.root)
            for key in essential:
                cache.protect(key)
                self.assertEqual(cache.get(key,now=110+iteration,ttl=60),{'rows':[1]})
            for n in range(73):
                key=dict(self.key,latest=n)
                if cache.get(key,now=110+iteration,ttl=60) is None:
                    cache.put(key,{'rows':[n]},now=110+iteration,ttl=60)
            self.assertLessEqual(len(list(self.root.glob('*.json'))),64)
        for key in essential:self.assertIsNone(self.cache.get(key,now=160,ttl=60))

    def setUp(self):
        self.assertIsNotNone(module, 'private bounded component cache must exist')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'cache'
        self.cache = module.ComponentCache(self.root)
        self.key = dict(method='v1', api='daily', day='2026-10-26')

    def test_round_trip_expiry_and_identity(self):
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        self.assertEqual(self.cache.get(self.key, now=159, ttl=60), {'rows': [1]})
        self.assertIsNone(self.cache.get(self.key, now=160, ttl=60))
        self.assertIsNone(self.cache.get(self.key, now=99, ttl=60))
        self.assertIsNone(self.cache.get(dict(self.key, method='v2'), now=110, ttl=60))
        self.assertIsNone(self.cache.get(dict(self.key, day='2026-10-27'), now=110, ttl=60))
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=5))
        self.assertIsNone(self.cache.get(self.key, now=161, ttl=3600))

    def test_private_permissions_and_atomic_failure_preserve_previous(self):
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        files = list(self.root.glob('*.json'))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)
        with patch.object(module.os, 'replace', side_effect=OSError('SECRET')):
            self.cache.put(self.key, {'rows': [2]}, now=110, ttl=60)
        self.assertEqual(self.cache.get(self.key, now=115, ttl=60), {'rows': [1]})
        self.assertFalse(list(self.root.glob('*.tmp')))

    def test_corruption_wrong_identity_and_symlink_fail_closed(self):
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        path = next(self.root.glob('*.json'))
        path.write_text('{')
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        record = json.loads(path.read_text()); record['key'] = {'method': 'forged'}
        path.write_text(json.dumps(record))
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))
        target = Path(self.temp.name) / 'target'
        target.write_text('SECRET'); path.unlink(); path.symlink_to(target)
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))
        self.cache.put(self.key, {'rows': [2]}, now=110, ttl=60)
        self.assertEqual(target.read_text(), 'SECRET')

    def test_overflowing_cache_timestamps_fail_closed(self):
        for field in ('saved', 'ttl'):
            with self.subTest(field=field):
                self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
                path = next(self.root.glob('*.json'))
                record = json.loads(path.read_text())
                record[field] = 10 ** 400
                path.write_text(json.dumps(record))
                self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))

    def test_overflowing_put_timestamps_do_not_replace_previous_record(self):
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        for now, ttl in ((10 ** 400, 60), (110, 10 ** 400)):
            with self.subTest(now=now, ttl=ttl):
                self.cache.put(self.key, {'rows': [2]}, now=now, ttl=ttl)
                self.assertEqual(self.cache.get(self.key, now=115, ttl=60), {'rows': [1]})

    def test_unsafe_directory_and_file_permissions_are_not_repaired(self):
        self.root.mkdir(mode=0o755)
        self.cache.put(self.key, {}, now=100, ttl=60)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o755)
        self.root.rmdir()
        outside = Path(self.temp.name) / 'outside'; outside.mkdir()
        self.root.symlink_to(outside, target_is_directory=True)
        self.cache.put(self.key, {}, now=100, ttl=60)
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))
        self.assertEqual(list(outside.iterdir()), [])

    def test_bounded_entries_oversize_and_nonfinite_rejected(self):
        for n in range(module.MAX_ENTRIES + 4):
            self.cache.put(dict(self.key, n=n), {'rows': [n]}, now=100+n, ttl=60)
        self.assertLessEqual(len(list(self.root.glob('*.json'))), module.MAX_ENTRIES)
        self.cache.put(self.key, {'rows': 'x' * module.MAX_BYTES}, now=150, ttl=60)
        self.assertIsNone(self.cache.get(self.key, now=151, ttl=60))
        self.cache.put(self.key, {'rows': float('nan')}, now=150, ttl=60)
        self.assertIsNone(self.cache.get(self.key, now=151, ttl=60))

    def test_abandoned_atomic_writes_do_not_disable_future_progress(self):
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        for n in range(4):
            path = self.root / (f'{n:032x}' + '.tmp')
            path.write_text('incomplete')
        self.cache.put(self.key, {'rows': [2]}, now=110, ttl=60)
        self.assertEqual(self.cache.get(self.key, now=115, ttl=60), {'rows': [2]})
        self.assertEqual(list(self.root.glob('*.tmp')), [])

    def test_insecure_or_hardlinked_record_is_never_read(self):
        self.cache.put(self.key, {'rows': [1]}, now=100, ttl=60)
        path = next(self.root.glob('*.json'))
        path.chmod(0o644)
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))
        path.chmod(0o600)
        os.link(path, Path(self.temp.name) / 'hardlink')
        self.assertIsNone(self.cache.get(self.key, now=110, ttl=60))

    def test_symlink_ancestor_is_not_traversed(self):
        target = Path(self.temp.name).resolve() / 'target'; target.mkdir()
        alias = Path(self.temp.name).resolve() / 'alias'; alias.symlink_to(target)
        cache = module.ComponentCache(alias / 'cache')
        cache.put(self.key, {}, now=100, ttl=60)
        self.assertEqual(list(target.iterdir()), [])


if __name__ == '__main__': unittest.main()
