#!/usr/bin/env python3
"""Use a USB drive as extra memory on Home Pi.

This is swap, not real RAM. Linux moves idle memory onto the USB drive when
RAM fills up. It is much slower than RAM, and it wears the drive. The app
never formats a drive. It only adds a swap file in free space.
"""
import argparse
import os
import shutil
import subprocess
import sys

SYS_BLOCK = os.environ.get('USB_RAM_SYS_BLOCK', '/sys/block')
SWAP_NAME = '.homepi-usb-swap'
DEFAULT_MB = 1024


def read_text(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return ''


def usb_drives():
    drives = []
    try:
        names = sorted(os.listdir(SYS_BLOCK))
    except OSError:
        return drives
    for name in names:
        if name.startswith(('loop', 'ram', 'zram')):
            continue
        base = os.path.join(SYS_BLOCK, name)
        removable = read_text(os.path.join(base, 'removable')) == '1'
        # USB disks show up as removable, or under a usb device path.
        device = os.path.realpath(os.path.join(base, 'device'))
        if not removable and '/usb' not in device:
            continue
        size_sectors = read_text(os.path.join(base, 'size')) or '0'
        drives.append({
            'name': name,
            'path': '/dev/' + name,
            'model': read_text(os.path.join(base, 'device', 'model')) or 'USB drive',
            'bytes': int(size_sectors) * 512,
            'mounts': mounts_for(name),
        })
    return drives


def mounts_for(disk):
    found = []
    try:
        with open('/proc/mounts') as fh:
            lines = fh.readlines()
    except OSError:
        return found
    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        src, dest = parts[0], parts[1]
        if src == '/dev/' + disk or src.startswith('/dev/' + disk):
            found.append(dest)
    return found


def swap_status():
    rows = []
    try:
        with open('/proc/swaps') as fh:
            next(fh, None)
            for line in fh:
                parts = line.split()
                if parts:
                    rows.append({'file': parts[0], 'size_kb': int(parts[2]), 'used_kb': int(parts[3])})
    except (OSError, ValueError, StopIteration):
        pass
    return rows


def human(num):
    value = float(num)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1024 or unit == 'TB':
            return '%.1f %s' % (value, unit)
        value /= 1024.0
    return str(num)


def need_root():
    if os.geteuid() == 0 or os.environ.get('USB_RAM_NO_SUDO') == '1':
        return
    os.execvp('sudo', ['sudo', '--', sys.executable, os.path.abspath(__file__)] + sys.argv[1:])


def run(cmd):
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def enable_swap(mount, size_mb):
    if not os.path.isdir(mount):
        raise SystemExit('That USB drive is not mounted, so there is nowhere safe to put the swap file.')
    free = shutil.disk_usage(mount).free
    want = size_mb * 1024 * 1024
    if free < want + 64 * 1024 * 1024:
        raise SystemExit('Not enough free space on %s. Free %s and try a smaller size.' % (mount, human(want)))
    path = os.path.join(mount, SWAP_NAME)
    if os.path.exists(path):
        run(['swapoff', path])
    with open(path, 'wb') as fh:
        fh.truncate(want)
    os.chmod(path, 0o600)
    made = run(['mkswap', path])
    if made.returncode:
        raise SystemExit(made.stderr.strip() or 'mkswap failed')
    on = run(['swapon', path])
    if on.returncode:
        raise SystemExit(on.stderr.strip() or 'swapon failed')
    return path


def disable_swap(mount):
    path = os.path.join(mount, SWAP_NAME)
    if not os.path.exists(path):
        raise SystemExit('No Home Pi swap file on %s.' % mount)
    off = run(['swapoff', path])
    if off.returncode:
        raise SystemExit(off.stderr.strip() or 'swapoff failed')
    os.remove(path)
    return path


def print_status():
    print('USB memory uses swap. It is slower than real RAM.')
    swaps = swap_status()
    if not swaps:
        print('Swap now: none')
    for row in swaps:
        print('Swap now: %s  %s used of %s' % (
            row['file'], human(row['used_kb'] * 1024), human(row['size_kb'] * 1024)))
    drives = usb_drives()
    if not drives:
        print('No USB drives found.')
        return drives
    for i, drive in enumerate(drives, 1):
        where = ', '.join(drive['mounts']) if drive['mounts'] else 'not mounted'
        print('%d. %s  %s  %s  %s' % (i, drive['path'], drive['model'].strip(), human(drive['bytes']), where))
    return drives


def interactive():
    need_root()
    while True:
        print()
        drives = print_status()
        print('[number] use that drive   [off] stop using it   [q] quit')
        choice = input('Choice: ').strip().lower()
        if choice in ('q', ''):
            return 0
        if choice == 'off':
            mounted = [d for d in drives if d['mounts']]
            if not mounted:
                print('No mounted USB drive.')
                continue
            need_root()
            for drive in mounted:
                path = os.path.join(drive['mounts'][0], SWAP_NAME)
                if os.path.exists(path):
                    disable_swap(drive['mounts'][0])
                    print('Stopped using %s as extra memory.' % drive['path'])
            continue
        if not choice.isdigit():
            print('Unknown choice.')
            continue
        index = int(choice) - 1
        if not (0 <= index < len(drives)):
            print('No drive with that number.')
            continue
        drive = drives[index]
        if not drive['mounts']:
            print('Mount the drive first. This app does not format USB drives.')
            continue
        raw = input('Swap size in MB [%d]: ' % DEFAULT_MB).strip() or str(DEFAULT_MB)
        try:
            size_mb = int(raw)
        except ValueError:
            print('Enter a size in MB.')
            continue
        print('This uses free space on %s. Files already on the drive stay.' % drive['mounts'][0])
        if input('Turn on USB memory? [y/N] ').strip().lower() != 'y':
            continue
        need_root()
        path = enable_swap(drive['mounts'][0], size_mb)
        print('USB memory is on: %s' % path)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='Use a USB drive as extra memory. This is swap, not real RAM.')
    parser.add_argument('command', nargs='?', default='menu', choices=('menu', 'status', 'on', 'off'))
    parser.add_argument('--mount', help='mounted USB folder')
    parser.add_argument('--mb', type=int, default=DEFAULT_MB)
    args = parser.parse_args(argv)
    if args.command == 'menu':
        return interactive()
    if args.command == 'status':
        print_status()
        return 0
    if not args.mount:
        print('Pass --mount with the USB folder.')
        return 1
    need_root()
    if args.command == 'on':
        print('USB memory is on: %s' % enable_swap(args.mount, args.mb))
        return 0
    print('USB memory is off: %s' % disable_swap(args.mount))
    return 0


if __name__ == '__main__':
    sys.exit(main())
