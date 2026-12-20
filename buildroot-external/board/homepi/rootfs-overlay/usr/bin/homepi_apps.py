"""Installed Home Pi apps and per-user shell commands (no network)."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z')
RESERVED = set(('appstore homepi listapps predict sudo '
                'alias bg break builtin cd command continue echo eval exec exit '
                'export false fc fg getopts hash help history jobs kill local '
                'logout printf pwd read readonly return set shift source test time '
                'trap true type ulimit umask unalias unset wait').split())
MARKER = 'app-store.sh'
VERSION = 'app-version.json'


def valid_name(name):
    return isinstance(name, str) and bool(NAME.fullmatch(name))


def safe_text(value):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in str(value)).split())


def apps_root():
    return Path(os.environ.get('HOMEPI_APPS_ROOT') or Path.home() / 'apps').absolute()


def command_dir():
    return Path.home() / '.local/share/homepi/commands'


def app_info(directory):
    if not valid_name(directory.name) or directory.is_symlink():
        return None
    script = directory / MARKER
    if script.is_symlink() or not script.is_file():
        return None
    version = '?'
    version_file = directory / VERSION
    if not version_file.is_symlink() and version_file.is_file():
        try:
            with version_file.open(encoding='utf-8') as stream:
                version = safe_text(json.loads(stream.read(4097)).get('version', '?'))[:48]
        except (OSError, ValueError, AttributeError):
            pass
    return {'name': directory.name, 'version': version or '?', 'path': directory}


def installed_apps():
    # Per-user installations win; system apps under /opt are visible to all users.
    roots = [apps_root()]
    if not os.environ.get('HOMEPI_APPS_ROOT'):
        roots.append(Path('/opt/apps'))
    found = {}
    for root in roots:
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for directory in children:
            app = app_info(directory)
            if app:
                found.setdefault(app['name'].lower(), app)
    return sorted(found.values(), key=lambda app: app['name'].lower())


def command_names(app):
    name = app['name']
    return set() if name.lower() in RESERVED else {name, name.lower()}


def sync_commands(dispatcher):
    """Only create managed links; don't replace anything in the user's home."""
    path = command_dir()
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or path.stat().st_uid != os.geteuid():
        raise OSError('Home Pi command directory is not owned by this user')
    dispatcher = Path(dispatcher).resolve()
    for app in installed_apps():
        for name in command_names(app):
            try:
                (path / name).symlink_to(dispatcher)
            except FileExistsError:
                pass


def launch(app, args):
    result = subprocess.run(['bash', MARKER, 'run', *args], cwd=app['path'])
    return result.returncode if result.returncode >= 0 else 128 - result.returncode


def main(dispatcher, argv):
    name = Path(dispatcher).name
    if name in {'listapps', 'homepi_apps.py'}:
        if argv == ['--sync']:
            sync_commands(dispatcher)
            return 0
        if argv:
            print('Usage: listapps', file=sys.stderr)
            return 2
        apps = installed_apps()
        if not apps:
            print('No App Store apps installed. Open appstore to find apps.')
            return 0
        direct_path = str(command_dir()) in os.environ.get('PATH', '').split(os.pathsep)
        for app in apps:
            cmd = app['name'].lower()
            link = command_dir() / cmd
            if not command_names(app):
                hint = ' (reserved command; use Installed in appstore)'
            elif direct_path and shutil.which(cmd) != str(link):
                hint = ' (name not on PATH or already in use; open Installed in appstore)'
            else:
                hint = ''
            print(f"{app['name']:<26} {app['version']}{hint}")
        if not direct_path:
            print('Sign out and sign back in to enable app names in this shell.')
        return 0
    for app in installed_apps():
        if name in command_names(app):
            return launch(app, argv)
    print(f'{safe_text(name)}: no longer installed (see listapps)', file=sys.stderr)
    return 127
