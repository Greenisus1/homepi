"""Catalog refresh behavior, safe reinstallation and publish payload scope."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import homepi_apps

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('homepi_store', HERE / 'homepi-store.py')
STORE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STORE)


def repo(name):
    return {'name': name, 'pushed_at': '2026-12-19', 'default_branch': 'main', 'description': ''}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        env = patch.dict(os.environ, {'HOME': temp.name, 'HOMEPI_APPS_ROOT': str(self.home/'apps')})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('HOMEPI_STORE_DEMO', None)

    def test_incremental_scan_and_failed_repo_keeps_last_good_row(self):
        stable, added, failed = [repo(name) for name in ('stable', 'added', 'failed')]
        old_stamp = ['2026-12-19', 'main', '']
        prior = {'stable': {'stamp': old_stamp, 'app': STORE.normalize(stable)},
                 'failed': {'stamp': [], 'app': STORE.normalize(failed)},
                 'removed': {'stamp': [], 'app': None}}

        def probe(item):
            if item == failed:
                raise OSError('timeout')
            return STORE.normalize(item)

        with patch.object(STORE, 'repo_list', return_value=(stable, added, failed)), \
             patch.object(STORE, 'probe', side_effect=probe) as mock:
            updated, partial = STORE.scan(prior)
        self.assertTrue(partial)
        self.assertEqual({call.args[0]['name'] for call in mock.call_args_list}, {'added', 'failed'})
        self.assertEqual(updated['failed'], prior['failed'])
        self.assertNotIn('removed', updated)
        STORE.save_cache(updated)
        self.assertEqual(STORE.load_cache(), updated)
        with patch.object(STORE, 'repo_list', side_effect=OSError('offline')):
            self.assertEqual(STORE.background_scan(False), 1)
        self.assertEqual(STORE.load_cache(), updated)

    def test_reinstall_preserves_old_data_and_rolls_back_failed_install(self):
        os.environ['HOMEPI_STORE_DEMO'] = 'unused.json'
        root = homepi_apps.apps_root()
        app = root/'my-app'
        app.mkdir(parents=True)
        (app/'app-store.sh').write_text('exit 0\n')
        (app/'save.txt').write_text('original')
        src = self.home/'source'
        src.mkdir()
        script = src/'app-store.sh'
        script.write_text('exit 12\n')
        meta = {'name': 'my-app', 'src': str(src)}
        with self.assertRaises(subprocess.CalledProcessError):
            STORE.install(meta)
        self.assertEqual((app/'save.txt').read_text(), 'original')
        script.write_text('exit 0\n')
        backup = STORE.install(meta)
        self.assertEqual((backup/'save.txt').read_text(), 'original')
        self.assertEqual((app/'app-store.sh').read_text(), 'exit 0\n')

    def test_old_install_is_discovered_and_shell_names_are_safe(self):
        root = homepi_apps.apps_root()
        for name in ('LegacyGame', 'exit'):
            directory = root/name
            directory.mkdir(parents=True)
            (directory/'app-store.sh').write_text('exit 0\n')
        self.assertEqual([app['name'] for app in homepi_apps.installed_apps()], ['exit', 'LegacyGame'])
        for app in homepi_apps.installed_apps():
            if app['name'] == 'LegacyGame':
                self.assertEqual(homepi_apps.command_names(app), {'LegacyGame', 'legacygame'})
            else:
                self.assertFalse(homepi_apps.command_names(app))


if __name__ == '__main__':
    unittest.main()
