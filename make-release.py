#!/usr/bin/env python3
"""Build the update metadata for the Greenisus1/homepi repo: system-version.json
+ manifest-<version>.json + payload files, from the Buildroot overlay.
Run before publishing the repo so installed Home Pis can self-update."""
import argparse, hashlib, json, os, sys

OVERLAY = 'buildroot-external/board/homepi/rootfs-overlay'
UPDATABLE_PREFIXES = ('usr/bin/',)
SKIP = {'usr/bin/homepi-login'}   # shell wrapper is static; skip list stays tiny
PROFILE = 'etc/profile.d/homepi-apps.sh'
STORE = {PROFILE, 'usr/bin/appstore', 'usr/bin/listapps', 'usr/bin/homepi_apps.py'}


def main(version, store_only=False):
    files = []
    for dirpath, _, fns in os.walk(OVERLAY):
        for fn in fns:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, OVERLAY)
            if store_only and rel not in STORE:
                continue
            if (rel != PROFILE and not rel.startswith(UPDATABLE_PREFIXES)) or rel in SKIP:
                continue
            with open(full, 'rb') as stream:
                body = stream.read()
            files.append({'path': rel,
                          'source': OVERLAY + '/' + rel,
                          'sha256': hashlib.sha256(body).hexdigest(),
                          'mode': 0o644 if rel == PROFILE or rel == 'usr/bin/homepi_apps.py' else 0o755})
    files.sort(key=lambda entry: entry['path'])
    if store_only and {entry['path'] for entry in files} != STORE:
        raise SystemExit('Incomplete App Store overlay; no manifest written.')
    mname = 'manifest-%s.json' % version
    with open(mname, 'w') as f:
        json.dump({'files': files}, f, indent=1)
    with open('system-version.json', 'w') as f:
        json.dump({'version': version, 'manifest': mname}, f, indent=1)
    print('release metadata for version %s: %d updatable files' % (version, len(files)))
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', nargs='?', default='1.0.0')
    parser.add_argument('--store-only', action='store_true', help='stage only the four App Store paths')
    args = parser.parse_args()
    sys.exit(main(args.version, args.store_only))
