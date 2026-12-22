#!/usr/bin/env python3
"""Find and download offline AI models.

Searches the public Hugging Face model API. No API key is used or accepted.
Only public GGUF models are listed, because those files run offline.
"""
import argparse
import json
import math
import os
import platform
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get('OFFLINE_MODELS_API', 'https://huggingface.co/api')
HUB = os.environ.get('OFFLINE_MODELS_HUB', 'https://huggingface.co')
USER_AGENT = 'offline-models/1.0'
DEFAULT_DIR = os.path.expanduser('~/offline-models')
PREFERRED_QUANTS = ('Q4_K_M', 'Q4_K_S', 'Q5_K_M', 'Q4_0', 'Q3_K_M', 'Q8_0')
PARAM_RE = re.compile(r'(?<![A-Za-z0-9.])(\d+(?:\.\d+)?)\s*[Bb](?![A-Za-z])')
OS_RESERVE = 1536 * 1024 * 1024


def fetch_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def search_models(query='', limit=20):
    params = {
        'filter': 'gguf',
        'sort': 'downloads',
        'direction': '-1',
        'limit': str(limit),
    }
    if query:
        params['search'] = query
    url = API + '/models?' + urllib.parse.urlencode(params)
    models = []
    for item in fetch_json(url):
        if item.get('private') or item.get('gated'):
            continue
        models.append(item)
    return models


def model_details(model_id):
    return fetch_json(API + '/models/' + urllib.parse.quote(model_id, safe='/'))


def model_files(model_id):
    tree = fetch_json(API + '/models/' + urllib.parse.quote(model_id, safe='/') + '/tree/main')
    files = []
    for item in tree:
        name = item.get('path') or ''
        if item.get('type') == 'file' and name.lower().endswith('.gguf'):
            files.append({'name': name, 'size': int(item.get('size') or 0)})
    files.sort(key=lambda f: f['size'])
    return files


def score_model(model):
    downloads = max(0, int(model.get('downloads') or 0))
    likes = max(0, int(model.get('likes') or 0))
    return math.log10(downloads + 1) * 2.0 + math.log10(likes + 1)


def _meminfo_bytes(name):
    try:
        with open('/proc/meminfo') as fh:
            for line in fh:
                if line.startswith(name + ':'):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def detect_hardware():
    total = _meminfo_bytes('MemTotal') or 0
    available = _meminfo_bytes('MemAvailable') or total
    # Rank against installed memory, not a momentary free-memory dip.
    budget = max(512 * 1024 * 1024, total - OS_RESERVE) if total else 0
    return {
        'ram_bytes': total,
        'available_bytes': available,
        'budget_bytes': budget,
        'cpus': os.cpu_count() or 1,
        'arch': platform.machine() or 'unknown',
    }


def model_params_b(model_id):
    matches = [float(value) for value in PARAM_RE.findall(model_id or '')]
    return max(matches) if matches else None


def estimate_q4_bytes(params_b):
    if not params_b:
        return None
    return int((params_b * 0.62 + 0.35) * 1024 ** 3)


def fit_bytes(model):
    if model.get('fit_bytes'):
        return int(model['fit_bytes'])
    return estimate_q4_bytes(model_params_b(model.get('id') or model.get('modelId')))


def hardware_rank_key(model, hardware):
    need = fit_bytes(model)
    budget = hardware.get('budget_bytes') or 0
    params = model_params_b(model.get('id') or model.get('modelId')) or 0
    if need is None or budget <= 0:
        return (0, 0, score_model(model))
    if need <= budget:
        # Fits: prefer the largest model that still leaves room to run.
        return (2, params, score_model(model))
    # Too big: keep the closest overflow ahead of much larger models.
    return (1, -need, score_model(model))


def rank_models(models, hardware=None):
    hardware = hardware or detect_hardware()
    return sorted(models, key=lambda model: hardware_rank_key(model, hardware), reverse=True)


def fit_label(model, hardware):
    need = fit_bytes(model)
    budget = hardware.get('budget_bytes') or 0
    if need is None:
        return 'size unknown'
    if budget and need <= budget:
        return 'fits, about %s' % human_size(need)
    return 'too big, about %s' % human_size(need)


def human_size(num):
    value = float(num)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1024 or unit == 'TB':
            return '%.1f %s' % (value, unit)
        value /= 1024.0
    return '%d B' % num


def recommend_file(files, max_bytes=None):
    usable = [f for f in files if max_bytes is None or f['size'] <= max_bytes]
    if not usable:
        return None
    for quant in PREFERRED_QUANTS:
        for item in usable:
            if quant.lower() in item['name'].lower():
                return item
    return usable[len(usable) // 2]


def download_file(model_id, filename, dest_dir, opener=None):
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(filename))
    partial = dest + '.part'
    url = '%s/%s/resolve/main/%s' % (HUB, model_id, urllib.parse.quote(filename))
    headers = {'User-Agent': USER_AGENT}
    existing = os.path.getsize(partial) if os.path.exists(partial) else 0
    if existing:
        headers['Range'] = 'bytes=%d-' % existing
    req = urllib.request.Request(url, headers=headers)
    open_url = opener or urllib.request.urlopen
    with open_url(req, timeout=60) as resp:
        mode = 'ab' if existing and getattr(resp, 'status', 200) == 206 else 'wb'
        if mode == 'wb':
            existing = 0
        total = resp.headers.get('Content-Length')
        total = existing + int(total) if total else None
        done = existing
        with open(partial, mode) as out:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if total:
                    pct = 100.0 * done / total
                    print('\r%s  %s / %s  %.0f%%' % (
                        os.path.basename(filename), human_size(done), human_size(total), pct),
                        end='', flush=True)
                else:
                    print('\r%s  %s' % (os.path.basename(filename), human_size(done)),
                          end='', flush=True)
    print()
    os.replace(partial, dest)
    return dest


def print_hardware(hardware):
    print('This machine: %s RAM, %s usable for a model, %s free right now, %s cores, %s.' % (
        human_size(hardware.get('ram_bytes') or 0),
        human_size(hardware.get('budget_bytes') or 0),
        human_size(hardware.get('available_bytes') or 0),
        hardware.get('cpus') or 1,
        hardware.get('arch') or 'unknown'))
    print('Ranked by hardware fit. Larger models that still fit come first.')


def print_models(models, hardware=None):
    hardware = hardware or detect_hardware()
    if not models:
        print('No public offline models matched.')
        return
    for i, model in enumerate(models, 1):
        print('%2d. %s' % (i, model.get('id') or model.get('modelId')))
        print('    %s   downloads %s   likes %s' % (
            fit_label(model, hardware),
            model.get('downloads') or 0, model.get('likes') or 0))


def choose_index(prompt, count):
    raw = input(prompt).strip()
    if not raw:
        return None
    try:
        index = int(raw)
    except ValueError:
        return None
    if 1 <= index <= count:
        return index - 1
    return None


def show_and_download(model_id, dest_dir, max_bytes=None):
    details = model_details(model_id)
    if details.get('gated') or details.get('private'):
        print('That model is gated or private, so it needs an account. Skipping it.')
        return 1
    files = model_files(model_id)
    if not files:
        print('No GGUF files found for %s.' % model_id)
        return 1
    print()
    print(model_id)
    print('downloads %s   likes %s' % (details.get('downloads') or 0, details.get('likes') or 0))
    if max_bytes is None:
        max_bytes = detect_hardware().get('budget_bytes') or None
    recommended = recommend_file(files, max_bytes)
    for i, item in enumerate(files, 1):
        mark = '  recommended' if recommended and item['name'] == recommended['name'] else ''
        too_big = max_bytes is not None and item['size'] > max_bytes
        print('%2d. %-48s %8s%s%s' % (
            i, item['name'], human_size(item['size']),
            '  over size limit' if too_big else '', mark))
    if not sys.stdin.isatty():
        return 0
    index = choose_index('Download which file number, or Enter to cancel? ', len(files))
    if index is None:
        return 0
    chosen = files[index]
    if max_bytes is not None and chosen['size'] > max_bytes:
        print('That file is larger than the size limit.')
        return 1
    path = download_file(model_id, chosen['name'], dest_dir)
    print('Saved %s' % path)
    return 0


def interactive(dest_dir, max_bytes):
    query = ''
    while True:
        print()
        print('Offline model finder')
        print('Public GGUF models from Hugging Face. No API key.')
        hardware = detect_hardware()
        print_hardware(hardware)
        models = rank_models(search_models(query, limit=40), hardware)[:15]
        print_models(models, hardware)
        print()
        print('[number] open model   [s] search   [b] best fit   [q] quit')
        choice = input('Choice: ').strip().lower()
        if choice in ('q', 'quit'):
            return 0
        if choice in ('s', 'search'):
            query = input('Search: ').strip()
            continue
        if choice in ('b', 'best', ''):
            query = ''
            continue
        if choice.isdigit():
            index = int(choice) - 1
            if 0 <= index < len(models):
                show_and_download(models[index]['id'], dest_dir, max_bytes)
            continue
        print('Unknown choice.')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Find and download offline AI models. No API key.')
    parser.add_argument('command', nargs='?', default='menu',
                        choices=('menu', 'best', 'search', 'files', 'download'))
    parser.add_argument('query', nargs='?', default='')
    parser.add_argument('--file', help='GGUF file name to download')
    parser.add_argument('--dir', default=DEFAULT_DIR, help='download folder')
    parser.add_argument('--max-gb', type=float, default=None, help='hide or refuse files larger than this')
    parser.add_argument('--limit', type=int, default=15)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    max_bytes = int(args.max_gb * 1024 ** 3) if args.max_gb else None

    try:
        if args.command == 'menu':
            return interactive(args.dir, max_bytes)
        if args.command in ('best', 'search'):
            query = '' if args.command == 'best' else args.query
            hardware = detect_hardware()
            models = rank_models(search_models(query, limit=max(args.limit, 40)), hardware)[:args.limit]
            if args.json:
                print(json.dumps(models, indent=2))
            else:
                print_hardware(hardware)
                print_models(models, hardware)
            return 0
        if args.command == 'files':
            if not args.query:
                print('Usage: offline_models.py files MODEL')
                return 1
            files = model_files(args.query)
            if args.json:
                print(json.dumps(files, indent=2))
            else:
                for item in files:
                    print('%s  %s' % (item['name'], human_size(item['size'])))
            return 0
        if args.command == 'download':
            if not args.query or not args.file:
                print('Usage: offline_models.py download MODEL --file NAME.gguf')
                return 1
            path = download_file(args.query, args.file, args.dir)
            print('Saved %s' % path)
            return 0
    except urllib.error.HTTPError as exc:
        print('The model site returned HTTP %s.' % exc.code, file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print('Could not reach the model site: %s' % exc.reason, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
