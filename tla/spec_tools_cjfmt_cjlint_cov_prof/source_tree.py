"""Read-only source selection shared by native replay and the verification driver."""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess

HERE = Path(__file__).resolve().parent
DEFAULT = '/root/cj_build/wt_010_tools'
PIN = 'dfb2f15e2f50b857ee8a7caacef53fad6a7d6baa'
MODEL = 'SpecToolsQuality'


def git(root, *args):
    return subprocess.check_output(
        ['git', '--no-optional-locks', '-C', str(root), *args],
        env=dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1'),
        timeout=10)


def snapshot(root):
    root = Path(root).resolve()
    if root.name == 'packages':
        root = root.parent
    if not (root/'packages').is_dir():
        raise ValueError(f'missing packages in {root}')
    meta = json.loads((HERE/'anchors.json').read_text())
    if (meta['pinned_commit'], meta['repo'], meta['suite']) != (
            PIN, 'cjcj-tools', 'tla/spec_tools_cjfmt_cjlint_cov_prof'):
        raise ValueError('unexpected anchor metadata')
    head = git(root, 'rev-parse', 'HEAD').decode().strip() if (root/'.git').exists() else None
    use_git = head and head != PIN
    print(f'[TOOLS] {root} HEAD={head or "export"} reading {PIN if use_git else "files"}')
    files = {}
    declarations = patterns = 0
    for entry in meta['anchors']:
        path = entry['file']
        if (entry['model'] != MODEL+'.tla' or entry['repo'] != meta['repo']
                or not path.startswith('packages/') or '..' in Path(path).parts or path in files):
            raise ValueError(f'invalid anchor {path}')
        blob = git(root, 'show', PIN+':'+path) if use_git else (root/path).read_bytes()
        source = files[path] = blob.decode()
        for sym in entry['symbols']:
            if not re.search(r'(?m)^\s*(?:(?:public|private|static|protected|open)\s+)*'
                             r'(?:class|struct|enum|func)\s+'+re.escape(sym)+r'\b', source):
                raise ValueError(f'missing declaration {path} {sym}')
            declarations += 1
        for pattern in entry['patterns']:
            if not re.search(pattern, source):
                raise ValueError(f'source drift {path} {pattern}')
            patterns += 1
    print(f'[ANCHORS] {len(files)} files, {declarations} declarations, {patterns} patterns')
    return files


def hashes(files):
    return {p: hashlib.sha256(s.encode()).hexdigest() for p, s in files.items()}
