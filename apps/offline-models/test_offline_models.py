import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import offline_models as om


class RankingTests(unittest.TestCase):
    def test_fitting_model_ranks_ahead_of_popular_giant(self):
        hardware = {'budget_bytes': 6 * 1024 ** 3, 'ram_bytes': 8 * 1024 ** 3, 'cpus': 4, 'arch': 'aarch64'}
        models = [
            {'id': 'org/Huge-70B-GGUF', 'downloads': 9000000, 'likes': 4000},
            {'id': 'org/Small-8B-GGUF', 'downloads': 1000, 'likes': 10},
            {'id': 'org/Tiny-1B-GGUF', 'downloads': 5000, 'likes': 20},
        ]
        ranked = om.rank_models(models, hardware)
        self.assertEqual([m['id'] for m in ranked], [
            'org/Small-8B-GGUF',
            'org/Tiny-1B-GGUF',
            'org/Huge-70B-GGUF',
        ])
        self.assertIn('fits', om.fit_label(ranked[0], hardware))
        self.assertIn('too big', om.fit_label(ranked[-1], hardware))

    def test_recommends_q4_under_limit(self):
        files = [
            {'name': 'model-Q2_K.gguf', 'size': 100},
            {'name': 'model-Q4_K_M.gguf', 'size': 200},
            {'name': 'model-Q8_0.gguf', 'size': 400},
        ]
        chosen = om.recommend_file(files, max_bytes=250)
        self.assertEqual(chosen['name'], 'model-Q4_K_M.gguf')

    def test_search_skips_gated_models(self):
        payload = [
            {'id': 'open/model', 'private': False, 'downloads': 3, 'likes': 1},
            {'id': 'locked/model', 'gated': 'auto', 'downloads': 9, 'likes': 9},
        ]
        with patch.object(om, 'fetch_json', return_value=payload):
            found = om.search_models('demo')
        self.assertEqual([m['id'] for m in found], ['open/model'])


class DownloadTests(unittest.TestCase):
    def test_download_writes_file(self):
        class FakeResponse:
            status = 200
            headers = {'Content-Length': '4'}

            def __init__(self):
                self._data = io.BytesIO(b'GGUF')

            def read(self, n):
                return self._data.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        dest = tempfile.mkdtemp()
        with patch('sys.stdout', new=io.StringIO()):
            path = om.download_file('org/model', 'tiny.gguf', dest, opener=lambda *a, **k: FakeResponse())
        self.assertEqual(open(path, 'rb').read(), b'GGUF')
        self.assertFalse(os.path.exists(path + '.part'))


class CliTests(unittest.TestCase):
    def test_best_json(self):
        models = [{'id': 'org/one', 'downloads': 5, 'likes': 1, 'private': False}]
        with patch.object(om, 'search_models', return_value=models), patch('sys.stdout', new=io.StringIO()) as out:
            self.assertEqual(om.main(['best', '--json']), 0)
            data = json.loads(out.getvalue())
        self.assertEqual(data[0]['id'], 'org/one')


if __name__ == '__main__':
    unittest.main()
