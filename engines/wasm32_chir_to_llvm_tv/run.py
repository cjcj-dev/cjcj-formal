#!/usr/bin/env python3
"""CHIR-to-LLVM translation validation and Z3 replay for wasm32-js."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from controls import CLOSURES, HELPER, MUTANTS

ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compiler_paths():
    home = os.getenv('CANGJIE_HOME')
    cmd = os.getenv('CJC') or (str(Path(home)/'bin/cjc') if home else 'cjc')
    found = shutil.which(cmd)
    if not found:
        raise ValueError('set CANGJIE_HOME or put a wasm32-js cjc on PATH')
    compiler = Path(found).resolve()
    return Path(home).resolve() if home else compiler.parent.parent, compiler


def inventory(names):
    if len(names) < 40 or len(MUTANTS) < 20 or not CLOSURES <= names.keys():
        raise ValueError('insufficient corpus or mutants')
    items = {f'smt2/llvm/{n}.smt2': (n,'llvm','unsat') for n in names}
    for n in CLOSURES:
        items[f'smt2/closures/{n}.smt2'] = (n,'closures','unsat')
    items[f'smt2/library/{HELPER}.smt2'] = (HELPER,'library','unsat')
    for key, (name, old, new) in MUTANTS.items():
        if name not in names and name != HELPER or old == new:
            raise ValueError(key)
        items[f'smt2/controls/{key}.smt2'] = (name,'library' if name == HELPER else 'llvm','sat')
    return items


def replay(base, report, names):
    expected = inventory(names)
    queries = report['queries']
    files = {p.relative_to(base).as_posix() for p in base.rglob('*.smt2')}
    if set(queries) != set(expected) or files != set(expected) or set(report['functions']) != set(names):
        raise ValueError(f'incomplete or unexpected inventory {files ^ set(expected)}')
    if report['target'] != 'wasm32-js' or 'p:32:32' not in report['datalayout']:
        raise ValueError('wrong target')
    for file in ('raw.chir', 'opt.chir', 'final.ll'):
        data = gzip.decompress((base/'artifacts'/(file+'.gz')).read_bytes())
        if hashlib.sha256(data).hexdigest() != report['dumps'][file]:
            raise ValueError('artifact digest mismatch for '+file)
    for key, attrs in expected.items():
        row = queries[key]
        if ((row['function'], row['stage'], row['expected']) != attrs or
                row['sha256'] != digest(base/key)):
            raise ValueError('query metadata or digest mismatch for '+key)
        if attrs[2] == 'sat':
            _, before, after = MUTANTS[Path(key).stem]
            if row['mutation'] != dict(before=before, after=after, llvm_as='valid'):
                raise ValueError('mutation mismatch for '+key)
        row.pop('status', None)
        row.pop('model', None)

    solver = shutil.which('z3')
    if not solver:
        raise ValueError('Z3 CLI required on PATH')

    def batch(keys):
        # Each file has a fresh SMT context and exactly one response.
        data = ''.join((base/k).read_text()+'(echo "END")\n(reset)\n' for k in keys)
        p = subprocess.run([solver, '-in'], input=data, capture_output=True, text=True, timeout=10)
        chunks = p.stdout.split('END\n')
        if p.returncode or p.stderr or '(error' in p.stdout or len(chunks) != len(keys)+1 or chunks[-1]:
            raise RuntimeError(f'invalid Z3 replay for {keys}\n{p.stdout}{p.stderr}')
        for key, output in zip(keys, chunks[:-1], strict=True):
            lines = output.strip().splitlines()
            if (not lines or lines[0] not in ('sat','unsat') or
                    (lines[0] == 'unsat' and len(lines) != 1)):
                raise RuntimeError(f'{key} inconclusive\n{output}')
            row = queries[key]
            row['status'] = lines[0]
            if lines[0] == 'sat':
                if len(lines) == 1:
                    model = subprocess.check_output([solver,'-in'], input=(base/key).read_text()+'(get-model)\n',
                                                    text=True, timeout=8)
                    lines = model.splitlines()
                if 'define-fun' not in '\n'.join(lines[1:]):
                    raise ValueError('no witness for '+key)
                row['model'] = '\n'.join(lines[1:])

    workers = min(os.cpu_count() or 1, 6)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(batch, [sorted(expected)[i::workers] for i in range(workers)]))
    for stage, total in [('llvm',len(names)), ('closures',len(CLOSURES)), ('library',1)]:
        count = sum(row['status']=='unsat' for row in queries.values()
                    if row['stage']==stage and row['expected']=='unsat')
        print(f'{stage}  {count}/{total} proved UNSAT')
    rejected = sum(r['status']=='sat' and r['expected']=='sat' for r in queries.values())
    print(f'mutants  {rejected}/{len(MUTANTS)} rejected SAT')
    failures = [k for k, r in queries.items() if r['status'] != r['expected']]
    report.update(functions_validated=len(names), refinements_proved=sum(
        r['status']=='unsat' for r in queries.values() if r['expected']=='unsat'),
        negative_controls_rejected=rejected, negative_controls_total=len(MUTANTS),
        smt2_queries_replayed=len(queries), failures=failures, passed=not failures,
        z3_cli=subprocess.check_output([solver,'-version'], text=True).strip())
    return failures


def main():
    start = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument('--offline', action='store_true', help='replay saved queries (default)')
    mode.add_argument('--live', action='store_true', help='regenerate from a wasm32-js SDK and replay')
    live = cli.parse_args().live
    print('wasm32-js translation', 'live' if live else 'offline', flush=True)
    source = ROOT/'corpus.cj'
    names = {m[1]:n for n, line in enumerate(source.read_text().splitlines(),1)
             if (m := re.match(r'^public func (\w+)\(', line))}
    hashes = {p.name:digest(p) for p in (source, ROOT/'controls.py')}
    if live:
        sdk, compiler = compiler_paths()
        from generate import generate
        with tempfile.TemporaryDirectory(prefix='.case-', dir=ROOT) as tmp:
            work = Path(tmp)
            output = work/'suite'
            output.mkdir()
            report = generate(work, output, source.read_bytes(), names, sdk, compiler, digest)
            report['inputs'] = hashes
            failures = replay(output, report, names)
            if not failures:
                (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
                for item in ('smt2', 'artifacts', 'report.json'):
                    if (ROOT/item).exists():
                        (ROOT/item).rename(work/item)
                    (output/item).rename(ROOT/item)
    else:
        report = json.loads((ROOT/'report.json').read_text())
        if hashes != report['inputs']:
            raise ValueError('corpus or controls changed, regenerate in live mode')
        failures = replay(ROOT, report, names)
    for k in failures:
        print('unexpected solver outcome', k, report['queries'][k].get('model',''), file=sys.stderr)
    print(f"{'FAIL' if failures else 'PASS'} {report['smt2_queries_replayed']} Z3 replays "
          f"in {time.monotonic()-start:.2f}s")
    return int(bool(failures))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ImportError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as e:
        sys.exit('FAIL '+str(e))
