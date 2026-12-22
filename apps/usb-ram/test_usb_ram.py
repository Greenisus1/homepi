import os
import tempfile
import unittest
from unittest.mock import patch

import usb_ram


class DriveTests(unittest.TestCase):
    def test_lists_only_usb_or_removable_disks(self):
        root = tempfile.mkdtemp()
        usb = os.path.join(root, 'sdb')
        internal = os.path.join(root, 'mmcblk0')
        os.makedirs(os.path.join(usb, 'device'))
        os.makedirs(os.path.join(internal, 'device'))
        open(os.path.join(usb, 'removable'), 'w').write('1\n')
        open(os.path.join(usb, 'size'), 'w').write('2048\n')
        open(os.path.join(usb, 'device', 'model'), 'w').write('Stick\n')
        open(os.path.join(internal, 'removable'), 'w').write('0\n')
        open(os.path.join(internal, 'size'), 'w').write('9999\n')
        with patch.object(usb_ram, 'SYS_BLOCK', root), patch.object(usb_ram, 'mounts_for', return_value=['/media/usb']):
            drives = usb_ram.usb_drives()
        self.assertEqual(len(drives), 1)
        self.assertEqual(drives[0]['name'], 'sdb')
        self.assertEqual(drives[0]['bytes'], 2048 * 512)

    def test_enable_refuses_unmounted_path(self):
        with self.assertRaises(SystemExit):
            usb_ram.enable_swap('/no/such/usb', 16)


class StatusTests(unittest.TestCase):
    def test_status_command(self):
        with patch.object(usb_ram, 'usb_drives', return_value=[]), patch.object(usb_ram, 'swap_status', return_value=[]):
            self.assertEqual(usb_ram.main(['status']), 0)


if __name__ == '__main__':
    unittest.main()
