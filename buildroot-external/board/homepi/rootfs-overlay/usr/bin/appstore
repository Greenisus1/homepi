#!/usr/bin/env python3
"""Home Pi's terminal App Store. Browse cached metadata, then refresh in background."""
from concurrent.futures import ThreadPoolExecutor
import curses
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import unicodedata
import urllib.error
from urllib.parse import quote
import urllib.request

import homepi_apps as local

VERSION = '1.1.0'
ORG = 'Greenisus1'
REPOS_URL = f'https://api.github.com/users/{ORG}/repos?per_page=100&type=owner'
RAW_URL = f'https://raw.githubusercontent.com/{ORG}'
TARBALL_URL = f'https://codeload.github.com/{ORG}'
SECTIONS = (
    ('apps', 'Apps', 'Utilities and everyday tools'),
    ('games', 'Games', 'Pick a game to play on your Pi'),
    ('games-3d', '3D games', 'A corner of the store for 3D games'),
    ('learning-games', 'Learning games', 'Quizzes and educational games'),
    ('desktop-apps', 'Desktop apps', 'Optional desktop and graphical apps'),
    ('beta', 'Beta', 'Experimental apps'),
    ('installed', 'Installed', 'Run your installed apps, even offline'),
)
CAT_KEYS = {key for key, _, _ in SECTIONS if key != 'installed'}


def demo_path():
    return os.environ.get('HOMEPI_STORE_DEMO')


def cache_path():
    return Path.home() / '.cache/homepi/store-catalog-v1.json'


def network_read(url, limit):
    request = urllib.request.Request(url, headers={'User-Agent': 'homepi-store'})
    with urllib.request.urlopen(request, timeout=8) as stream:
        body = stream.read(limit + 1)
    if len(body) > limit:
        raise ValueError('Catalog response exceeded size limit')
    return body


def normalize(app, expected=None):
    if not isinstance(app, dict) or not local.valid_name(app.get('name')):
        return None
    if expected is not None and expected != app['name']:
        return None
    category = app.get('category')
    if not isinstance(category, str) or category not in CAT_KEYS:
        category = 'apps'
    branch = app.get('branch', 'main')
    if not isinstance(branch, str) or not branch or len(branch) > 250:
        return None
    result = {
        'name': app['name'], 'category': category, 'branch': branch,
        'version': local.safe_text(app.get('version') or '?')[:48],
        'description': local.safe_text(app.get('description') or '')[:600],
        'pushed': local.safe_text(app.get('pushed') or '')[:32],
    }
    if demo_path() and isinstance(app.get('src'), str):
        result['src'] = app['src']
    return result


def load_cache():
    try:
        with cache_path().open(encoding='utf-8') as stream:
            data = json.load(stream)
        if not isinstance(data, dict):
            return {}
        out = {}
        for name, state in data.items():
            if not local.valid_name(name) or not isinstance(state, dict):
                continue
            app = normalize(state.get('app'), name)
            if state.get('app') is not None and app is None:
                continue
            out[name] = {'stamp': state.get('stamp'), 'app': app}
        return out
    except (OSError, ValueError):
        return {}


def save_cache(data):
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix='.store-', delete=False) as stream:
        json.dump(data, stream, sort_keys=True)
    os.replace(stream.name, path)


def repo_list():
    page = 1
    while True:
        rows = json.loads(network_read(f'{REPOS_URL}&page={page}', 2_500_000))
        if not isinstance(rows, list):
            raise ValueError('Unexpected catalog response')
        yield from rows
        if len(rows) < 100:
            return
        page += 1


def probe(repo):
    name = repo['name']
    branch = repo['default_branch']
    prefix = f'{RAW_URL}/{quote(name, safe="")}/{quote(branch, safe="")}'
    try:
        marker = network_read(f'{prefix}/{local.MARKER}', 256_000).decode('utf-8')
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    head = marker.splitlines()[:5]
    version = None
    try:
        data = json.loads(network_read(f'{prefix}/{local.VERSION}', 16_384))
        if isinstance(data, dict):
            version = data.get('version')
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    # Preserve older Home Pi entries identified by their version file, plus the
    # official DietPi marker for apps without version metadata.
    if '# pi-app-store: 1' not in head and version is None:
        return None
    fields = {}
    for line in head:
        key, sep, value = line.partition(':')
        if sep:
            fields[key.strip()] = value.strip()
    return normalize({'name': name, 'branch': branch, 'version': version,
                      'category': fields.get('# pi-app-store-category', '').lower(),
                      'description': (fields.get('# pi-app-store-description')
                                      or repo.get('description')),
                      'pushed': repo.get('pushed_at')})


def scan(previous, force=False):
    if demo_path():
        with open(demo_path(), encoding='utf-8') as stream:
            apps = [normalize(row) for row in json.load(stream)]
        return {app['name']: {'stamp': None, 'app': app} for app in apps if app}, False
    candidates = [repo for repo in repo_list()
                  if isinstance(repo, dict) and local.valid_name(repo.get('name'))
                  and isinstance(repo.get('default_branch'), str) and repo['default_branch']
                  and not repo.get('fork') and not repo.get('archived')]
    partial = False

    def refresh(repo):
        name = repo['name']
        old = previous.get(name)
        stamp = [repo.get('pushed_at'), repo['default_branch'], repo.get('description')]
        if not force and old and old.get('stamp') == stamp:
            return name, old, False
        try:
            return name, {'stamp': stamp, 'app': probe(repo)}, False
        except (OSError, ValueError):
            return name, old, True

    current = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, state, failed in pool.map(refresh, candidates):
            if state is not None:
                current[name] = state
            partial |= failed
    return current, partial


def background_scan(force):
    """Single per-user scanner, detached so closing the store doesn't stop it."""
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / 'store-catalog.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 3  # Another instance is already updating this catalog.
        try:
            updated, partial = scan(load_cache(), force)
            save_cache(updated)
            return 2 if partial else 0
        except (OSError, ValueError):
            return 1


def catalog_rows(data):
    apps = sorted((row['app'] for row in data.values() if row.get('app')),
                  key=lambda app: app['name'].lower())
    return sorted(apps, key=lambda app: app['pushed'], reverse=True)


def install(app):
    name = app['name']
    if not local.valid_name(name):
        raise ValueError('Invalid app name')
    root = local.apps_root()
    root.mkdir(parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.geteuid():
        raise OSError('Install folder is not owned by this user')
    dest = root / name
    with (root / '.homepi-store.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
            raise OSError('Install path is not an app directory')
        with tempfile.TemporaryDirectory(dir=root, prefix='.store-') as scratch:
            scratch = Path(scratch)
            staged = scratch / name
            if demo_path():
                shutil.copytree(app['src'], staged, symlinks=True)
            else:
                tgz = scratch / 'download.tar.gz'
                branch = quote(app['branch'], safe='')
                url = f'{TARBALL_URL}/{quote(name, safe="")}/tar.gz/refs/heads/{branch}'
                with urllib.request.urlopen(url, timeout=20) as response, tgz.open('wb') as stream:
                    shutil.copyfileobj(response, stream)
                unpacked = scratch / 'unpacked'
                unpacked.mkdir()
                with tarfile.open(tgz, 'r:gz') as archive:
                    archive.extractall(unpacked, filter='data')
                entries = list(unpacked.iterdir())
                if len(entries) != 1 or entries[0].is_symlink() or not entries[0].is_dir():
                    raise ValueError('Unexpected archive contents')
                entries[0].rename(staged)
            if not local.app_info(staged):
                raise ValueError('App has no valid app-store.sh')
            backup = None
            if dest.exists():
                # Keep every prior install intact, including any user data in it.
                backup_root = root / '.previous'
                backup_root.mkdir(mode=0o700, exist_ok=True)
                if backup_root.is_symlink():
                    raise OSError('App backup folder must not be a symlink')
                backup = Path(tempfile.mkdtemp(dir=backup_root, prefix=f'{name}-')) / name
                dest.rename(backup)
            try:
                staged.rename(dest)
                subprocess.run(['bash', local.MARKER, 'install'], cwd=dest, check=True)
            except BaseException:
                if dest.exists():
                    dest.rename(staged)  # only new staging data, never the previous install
                if backup is not None:
                    backup.rename(dest)
                raise
    dispatcher = Path(__file__).resolve().with_name('listapps')
    if not dispatcher.exists():
        dispatcher = Path(shutil.which('listapps') or '/usr/bin/listapps')
    if dispatcher.is_file():
        local.sync_commands(dispatcher)
    return backup


def clip(text, width):
    if width <= 0:
        return ''
    cells = 0
    last = 0
    for index, char in enumerate(text):
        step = 0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in 'WF' else 1
        cells += step
        if cells <= width - 1:
            last = index + 1
        if cells > width:
            return text[:last] + '…'
    return text


def palette():
    # Restore the DietPi store's blue header, cyan selection, light key bar,
    # and per-section block colors without importing its package manager.
    base = {'header': curses.A_REVERSE | curses.A_BOLD,
            'footer': curses.A_REVERSE, 'selected': curses.A_REVERSE | curses.A_BOLD,
            'muted': curses.A_DIM, 'brand': curses.A_BOLD, 'yes': curses.A_BOLD,
            'hot': curses.A_BOLD}
    if not curses.has_colors() or 'NO_COLOR' in os.environ:
        return base
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    black, white, blue = curses.COLOR_BLACK, curses.COLOR_WHITE, curses.COLOR_BLUE
    cyan, magenta = curses.COLOR_CYAN, curses.COLOR_MAGENTA
    green, yellow = curses.COLOR_GREEN, curses.COLOR_YELLOW
    colors = [('header', white, blue, curses.A_BOLD), ('footer', black, white, 0),
              ('selected', black, cyan, curses.A_BOLD), ('muted', white, bg, curses.A_DIM),
              ('brand', cyan, bg, curses.A_BOLD), ('yes', green, bg, curses.A_BOLD),
              ('hot', yellow, bg, curses.A_BOLD), ('apps', cyan, bg, curses.A_BOLD),
              ('games', magenta, bg, curses.A_BOLD), ('games-3d', green, bg, curses.A_BOLD),
              ('learning-games', yellow, bg, curses.A_BOLD), ('desktop-apps', blue, bg, curses.A_BOLD),
              ('beta', magenta, bg, curses.A_BOLD), ('installed', green, bg, curses.A_BOLD),
              ('logo0', cyan, blue, 0), ('logo1', magenta, blue, 0),
              ('logo2', green, blue, 0), ('logo3', yellow, blue, 0)]
    for i, (name, fg, bg, attr) in enumerate(colors, 1):
        if i >= curses.COLOR_PAIRS:
            break
        curses.init_pair(i, fg, bg)
        base[name] = curses.color_pair(i) | attr
    return base


def draw(scr, colors, section, rows, pos, top, counts, status, scanning, first_run):
    scr.erase()
    h, w = scr.getmaxyx()

    def put(y, x, text, attr=0):
        width = w - x - 1
        if 0 <= y < h and width > 0 and x >= 0:
            try:
                scr.addstr(y, x, clip(text, width), attr)
            except curses.error:
                pass

    def bar(y, x, size, text, attr):
        put(y, x, clip(text, size).ljust(size), attr)

    if h < 11 or w < 32:
        put(0, 0, 'Pi App Store'); put(2, 0, 'Resize terminal (min. 32x11)'); put(4, 0, 'Q Quit')
        scr.refresh()
        return 0
    bar(0, 0, w - 1, '           Pi App Store', colors['header'])
    for i in range(4):
        put(0, 2+i*2, '██', colors.get(f'logo{i}', colors['header']))
    if w >= 50:
        put(0, w - 11, 'HOME PI', colors['header'])
    key, title, desc = SECTIONS[section]
    wide = w >= 72 and h >= 16
    left = 24 if wide else 1
    if wide:
        put(2, 2, 'BROWSE SECTIONS', colors['muted'] | curses.A_BOLD)
        for i, (sid, label, _) in enumerate(SECTIONS):
            attr = colors['selected'] if i == section else 0
            sublabel = '  '+label if sid == 'games-3d' else label
            y = 4 + i + (i // 3 if h >= 20 else 0)
            bar(y, 1, left-4, f'   {sublabel:<14} {counts[sid]:>2}', attr)
            put(y, 2, '▌' if i == section else '█', colors.get(sid, colors['brand']))
        for y in range(2, h - 3):
            put(y, left-2, '│', colors['muted'])
        if h >= 21:
            put(h-5, 2, 'Tab: next section', colors['muted'])
    else:
        put(1, 1, f'‹  SECTION {section+1}/{len(SECTIONS)}   TAB OR ← →  ›', colors['muted'])
    put(2, left, title.upper(), colors['brand'])
    put(3, left, desc, colors['muted'])
    span = w-left-2
    name_w = min(27, max(12, span//2))
    put(4, left+3, 'APP', colors['muted'])
    put(4, left+name_w+2, 'STATUS', colors['muted'])
    if span >= 47:
        put(4, left+name_w+16, 'VERSION', colors['muted'])
    detail_h = 4 if h >= 17 else 2
    body_y = 5
    detail_y = h - detail_h - 2
    body_h = max(1, detail_y - body_y)
    top = max(0, min(top, pos, len(rows)-body_h))
    top = max(top, pos - body_h + 1)
    if not rows:
        msg = ('Building a catalog for this Pi…' if first_run and scanning and key != 'installed'
               else 'No installed apps yet.' if key == 'installed'
               else 'No apps in this section yet.')
        put(body_y, left+1, msg, colors['muted'])
    for index, app in enumerate(rows[top:top+body_h], top):
        y = body_y + index - top
        selected = index == pos
        badge = ('Installed' if app.get('installed') else 'Available')
        label = ' › ' if selected else '   '
        attr = colors['selected'] if selected else 0
        bar(y, left, span, f"{label}{clip(app['name'], name_w-3)}", attr)
        put(y, left+name_w, '● '+badge, attr or (colors['yes'] if app.get('installed') else colors['muted']))
        if span >= 47 and app['version'] != '?':
            put(y, left+name_w+16, 'v' + app['version'], attr or colors['muted'])
    if top:
        put(body_y, left+span-1, '▲', colors['muted'])
    if top+body_h < len(rows):
        put(detail_y-1, left+span-1, '▼', colors['muted'])
    if rows:
        if h >= 17:
            app = rows[pos]
            title = ' ' + clip(app['name'], span-7) + ' '
            put(detail_y, left, '╭─' + title + ('─' * (span - len(title) - 3)) + '╮', colors['muted'])
            put(detail_y, left+2, title, colors['brand'])
            snippets = textwrap.wrap(app.get('description') or 'No description provided.', max(1, span-4))
            for line in range(2):
                put(detail_y+1+line, left, '│', colors['muted'])
                if line < len(snippets):
                    fragment = snippets[line] + ('…' if line == 1 and len(snippets) > 2 else '')
                    put(detail_y+1+line, left+2, clip(fragment, span-4))
                put(detail_y+1+line, left+span-1, '│', colors['muted'])
            put(detail_y+3, left, '╰' + ('─' * (span-2)) + '╯', colors['muted'])
        else:
            put(detail_y, left, rows[pos].get('description') or '', colors['muted'])
    put(h-2, 2, status or ('Checking catalog in background…' if first_run and scanning else ''), colors['hot'])
    action = 'Run' if rows and rows[pos].get('installed') else 'Install'
    hint = f'Tab Sections   ↑↓ Move   Enter {action}   R Refresh   Q Quit'
    if w < 58:
        hint = f'Tab Sections  ↑↓ Move  Enter {action}  R  Q' if w >= 44 else f'Tab Sections  Enter {action}  R  Q'
    bar(h-1, 0, w - 1, ' ' + hint, colors['footer'])
    scr.refresh()
    return top


def store(scr):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    colors = palette()
    scr.keypad(True)
    scr.timeout(150)
    data = load_cache()
    scan_process = None
    first_run = not cache_path().is_file()
    section = pos = top = 0
    status = ''
    pending = None
    installed = {app['name'].lower(): app for app in local.installed_apps()}

    def cache_stamp():
        try:
            st = cache_path().stat()
            return st.st_ino, st.st_mtime_ns
        except OSError:
            return None

    def refresh(force=False):
        nonlocal scan_process, status
        if scan_process is not None:
            return
        args = [sys.executable, os.path.abspath(__file__), '--scan-catalog']
        if force:
            args.append('--force')
        try:
            scan_process = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            start_new_session=True)
        except OSError:
            status = 'Could not start the catalog scan.'

    def current_rows():
        catalog = catalog_rows(data)
        if SECTIONS[section][0] == 'installed':
            meta = {app['name'].lower(): app for app in catalog}
            return [{**meta.get(k, {}), **app, 'installed': True} for k, app in installed.items()]
        return [dict(app, installed=app['name'].lower() in installed) for app in catalog
                if app['category'] == SECTIONS[section][0]]

    def leave_screen():
        curses.endwin()
        scr.timeout(-1)

    def resume_screen():
        scr.timeout(150)
        scr.clearok(True)

    observed = cache_stamp()
    refresh()
    while True:
        rows = current_rows()
        stamp = cache_stamp()
        if stamp is not None and stamp != observed:
            observed = stamp
            selected = rows[pos]['name'] if pos < len(rows) else None
            data = load_cache()
            first_run = False
            rows = current_rows()
            pos = next((i for i, app in enumerate(rows) if app['name'] == selected), pos)
        if scan_process is not None and scan_process.poll() is not None:
            code, scan_process = scan_process.returncode, None
            if not pending:
                if code == 1:
                    status = ('Offline or catalog unavailable. Using saved catalog.' if data
                              else 'Catalog unavailable. Press R to retry.')
                elif code == 2:
                    status = 'Some apps could not be checked; kept last known entries.'
                elif status == 'Refreshing catalog…':
                    status = 'Another catalog scan is running.' if code == 3 else ''
        pos = min(pos, max(0, len(rows)-1))
        counts = {key: 0 for key, _, _ in SECTIONS}
        counts['installed'] = len(installed)
        for app in catalog_rows(data):
            counts[app['category']] += 1
        top = draw(scr, colors, section, rows, pos, top, counts, status, scan_process is not None, first_run)
        k = scr.getch()
        if pending:
            if k in (ord('n'), ord('N'), 27, ord('q')):
                pending = None
                status = ''
            elif k in (ord('y'), ord('Y')):
                app, pending = pending, None
                leave_screen()
                try:
                    backup = install(app)
                    status = f"Installed {app['name']} {app['version']}."
                    if backup:
                        status += ' Previous install kept in .previous.'
                except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as exc:
                    status = f'Install failed: {local.safe_text(exc)}'
                finally:
                    installed = {app['name'].lower(): app for app in local.installed_apps()}
                    resume_screen()
            continue
        if k in (ord('q'), ord('Q'), 27):
            return 0
        if k in (9, curses.KEY_RIGHT, ord('l'), curses.KEY_LEFT, curses.KEY_BTAB, ord('h')):
            step = -1 if k in (curses.KEY_LEFT, curses.KEY_BTAB, ord('h')) else 1
            section = (section + step) % len(SECTIONS)
            top = pos = 0
            status = ''
        elif k in (curses.KEY_UP, ord('k')):
            pos = max(0, pos - 1)
        elif k in (curses.KEY_DOWN, ord('j')):
            pos = min(max(0, len(rows)-1), pos + 1)
        elif k in (ord('r'), ord('R'), curses.KEY_F5):
            status = 'Refreshing catalog…'
            refresh(force=True)
        elif k in (10, 13, curses.KEY_ENTER, ord('i')) and rows:
            app = rows[pos]
            name = app['name']
            if app.get('installed') and k != ord('i'):
                leave_screen()
                try:
                    code = local.launch(installed[name.lower()], [])
                    status = f'{name} exited with status {code}.' if code else f'Closed {name}.'
                except OSError as exc:
                    status = f'Run failed: {local.safe_text(exc)}'
                finally:
                    resume_screen()
            elif SECTIONS[section][0] != 'installed':
                pending = app
                verb = 'Reinstall' if app['installed'] else 'Install'
                owner = ' as root' if os.geteuid() == 0 else ''
                status = f'{verb} {name} from {ORG}{owner}? [y/N]'


def main():
    if '--scan-catalog' in sys.argv:
        return background_scan('--force' in sys.argv)
    if '--version' in sys.argv:
        print(VERSION)
        return 0
    if '--list' in sys.argv:
        data = load_cache()
        if not cache_path().is_file():
            try:
                if background_scan(False) == 1:
                    raise OSError('press R in the store to retry')
                data = load_cache()
            except (OSError, ValueError) as exc:
                print(f'appstore: catalog unavailable: {exc}', file=sys.stderr)
                return 1
        installed = {app['name'].lower(): app for app in local.installed_apps()}
        for app in catalog_rows(data):
            found = installed.get(app['name'].lower())
            state = f"installed {found['version']}" if found else 'not installed'
            print(f"{app['name']:<24} {app['version']:<8} {state}")
        return 0
    os.environ.setdefault('ESCDELAY', '30')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print('appstore: needs a real terminal. Use listapps or appstore --list.', file=sys.stderr)
        return 2
    try:
        return curses.wrapper(store)
    except curses.error as exc:
        print(f'appstore: terminal error: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
