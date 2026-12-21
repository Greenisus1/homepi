import hashlib, json, os, subprocess, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class SetupScripts(unittest.TestCase):
    def test_enable_services_syntax(self):
        path = os.path.join(HERE, 'update-1.1.10/usr/bin/homepi-enable-services')
        r = subprocess.run(['sh', '-n', path], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(path).read()
        self.assertIn('multi-user.target', text)
        self.assertIn('display-manager.service', text)
        self.assertIn('/var/lib/hpremote', text)
        self.assertIn('homepi-watchdog.service', text)

    def test_connect_setup_syntax(self):
        path = os.path.join(HERE, 'update-1.1.10/usr/bin/homepi-connect-setup')
        r = subprocess.run(['sh', '-n', path], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(path).read()
        self.assertIn('rpi-connect', text)
        self.assertIn('enable-linger', text)

    def test_service_units_start_python_directly(self):
        for name in ('homepi-fanctl.service', 'homepi-watchdog.service'):
            text = open(os.path.join(HERE, 'update-1.1.10/etc/systemd/system', name)).read()
            self.assertIn('ExecStart=/usr/bin/python3 /usr/bin/', text)
            self.assertIn('Type=simple', text)

    def test_release_manifest_matches_payloads(self):
        manifest = json.load(open(os.path.join(HERE, 'manifest-1.1.10.json')))
        version = json.load(open(os.path.join(HERE, 'system-version.json')))
        self.assertEqual(version['version'], '1.1.10')
        self.assertEqual(version['manifest'], 'manifest-1.1.10.json')
        paths = {entry['path'] for entry in manifest['files']}
        for needed in (
            'usr/bin/fanctl.py',
            'usr/bin/watchdogd.py',
            'usr/bin/hpremote',
            'usr/bin/homepi-enable-services',
            'usr/bin/homepi-connect-setup',
            'etc/systemd/system/homepi-fanctl.service',
            'etc/systemd/system/homepi-watchdog.service',
            'etc/systemd/system/homepi-connect-setup.service',
            'etc/systemd/user/rpi-connect-wayvnc.service.d/10-homepi-console.conf',
        ):
            self.assertIn(needed, paths)
        for entry in manifest['files']:
            body = open(os.path.join(HERE, entry['source']), 'rb').read()
            self.assertEqual(hashlib.sha256(body).hexdigest(), entry['sha256'], entry['path'])


if __name__ == '__main__':
    unittest.main()
