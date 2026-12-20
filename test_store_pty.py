"""Offline tests of the packaged store and shell commands in a real PTY."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import tempfile
import termios
import time
import unittest


HERE = Path(__file__).resolve().parent
OVERLAY = HERE / 'buildroot-external/board/homepi/rootfs-overlay'


class Terminal:
    def __init__(self, env, size=(27, 100)):
        self.master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', *size, 0, 0))
        self.process = subprocess.Popen([str(OVERLAY / 'usr/bin/appstore')],
                                        stdin=slave, stdout=slave, stderr=slave, env=env)
        os.close(slave)
        self.buf = bytearray()

    def wait_text(self, text, timeout=6):
        end = time.monotonic() + timeout
        needle = text.encode()
        while time.monotonic() < end:
            if needle in self.buf:
                return
            if select.select([self.master], [], [], 0.1)[0]:
                try:
                    self.buf.extend(os.read(self.master, 65536))
                except OSError:
                    break
        raise AssertionError(f'Expected {text!r}; last output: {bytes(self.buf[-3500:])!r}')

    def send(self, keys):
        os.write(self.master, keys)

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=3)
        os.close(self.master)


class StorePTYTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.home = Path(workspace.name)
        self.catalog = self.home / 'catalog.json'
        self.env = {**os.environ, 'TERM': 'xterm-256color', 'HOME': str(self.home),
                    'PATH': f'{OVERLAY / "usr/bin"}:{os.environ["PATH"]}',
                    'HOMEPI_STORE_DEMO': str(self.catalog),
                    'HOMEPI_APPS_ROOT': str(self.home / 'apps')}
        self.src = self.home / 'demogame'
        self.src.mkdir()
        (self.src / 'app-version.json').write_text('{"version":"1.2.0"}')
        (self.src / 'app-store.sh').write_text('''#!/bin/bash
case "$1" in
    install) touch .installed-by-store ;;
    run) shift; printf 'ARG:%s\\n' "$@" ;;
esac
''')
        self.row = {'name': 'demogame', 'version': '1.2.0', 'description': 'Demo entry',
                    'category': 'games', 'src': str(self.src)}
        self.cache = self.home / '.cache/homepi/store-catalog-v1.json'

    def open_store(self, size=(27, 100)):
        term = Terminal(self.env, size)
        self.addCleanup(term.close)
        return term

    def wait_file(self, check):
        for _ in range(120):
            if check():
                return
            time.sleep(0.05)
        self.fail('Catalog cache did not reach the expected state')

    def shell(self, shell, args):
        program = f'. "{OVERLAY / "etc/profile.d/homepi-apps.sh"}"; ' + args
        return subprocess.run([*shell, '-c', program], env=self.env,
                              cwd=self.home, check=True, capture_output=True, text=True).stdout

    def test_fresh_catalog_install_and_offline_launch(self):
        self.catalog.write_text(json.dumps([self.row]))
        term = self.open_store()
        term.wait_text('Pi App Store')
        term.send(b'\t')
        term.wait_text('Pick a game')
        term.wait_text('demogame')
        term.send(b'\r')
        term.wait_text('from Greenisus1')
        term.send(b'y')
        term.wait_text('Installed demogame 1.2.0.')
        term.send(b'q')
        self.assertEqual(term.process.wait(timeout=3), 0)
        self.assertTrue((self.home / 'apps/demogame/.installed-by-store').is_file())
        self.assertTrue(self.cache.exists())
        output = self.shell(['/bin/bash'], 'listapps; demogame "a b" "\$(not-run)"')
        self.assertIn('demogame', output)
        self.assertIn('ARG:a b\nARG:$(not-run)', output)
        if Path('/usr/bin/busybox').exists():
            self.assertIn('ARG:ash shell', self.shell(['/usr/bin/busybox', 'ash'],
                                                     'demogame "ash shell"'))
        self.env['HOMEPI_STORE_DEMO'] = str(self.home / 'offline.json')
        cached = self.open_store((17, 48))
        cached.wait_text('Pi App Store')
        cached.send(b'\t')
        cached.wait_text('demogame')
        saved = json.loads(self.cache.read_text())
        self.assertIn('demogame', saved)
        cached.send(b'q')
        self.assertEqual(cached.process.wait(timeout=3), 0)

    def test_cached_catalog_renders_before_scan_and_updates_without_restart(self):
        self.catalog.write_text(json.dumps([self.row]))
        result = subprocess.run([str(OVERLAY / 'usr/bin/appstore'), '--scan-catalog'], env=self.env)
        self.assertEqual(result.returncode, 0)
        fifo = self.home / 'pending-scan'
        os.mkfifo(fifo)
        self.env['HOMEPI_STORE_DEMO'] = str(fifo)
        term = self.open_store()
        term.send(b'\t')
        term.wait_text('demogame')
        # While the fixture holds the scan, cached content is already navigable.
        with fifo.open('w') as handle:
            json.dump([self.row, {**self.row, 'name': 'new-game'}], handle)
        term.wait_text('new-game')
        self.wait_file(lambda: 'new-game' in json.loads(self.cache.read_text()))
        term.send(b'q')
        self.assertEqual(term.process.wait(timeout=3), 0)


if __name__ == '__main__':
    unittest.main()
