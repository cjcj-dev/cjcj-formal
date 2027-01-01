#!/usr/bin/env python3
"""Verify the bounded contracts and check native counterexamples against pinned sources."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import monotonic

sys.dont_write_bytecode = True
import bfs
from bfs import require
import check_spec_tools_quality_smt as smt
from source_tree import DEFAULT, HERE, MODEL, PIN, snapshot, hashes
from findings import audit


def verify_tlc(states):
    base = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java_cand = os.environ.get('JAVA') or (str(base/'jre/bin/java') if (base/'jre/bin/java').is_file() else shutil.which('java'))
    jar_cand = next((p for p in (os.environ.get('TLA2TOOLS_JAR'), str(base/'tla2tools.jar'), '/usr/local/lib/tla2tools.jar', '/usr/share/java/tla2tools.jar') if p and Path(p).is_file()), None)
    if not java_cand or not jar_cand:
        raise FileNotFoundError(f'need Java ({java_cand}) and TLC ({jar_cand})')
    java = Path(java_cand).resolve()
    jar = Path(jar_cand).resolve()
    original = (HERE/(MODEL+'.cfg')).read_text()
    controls = [('early', 'Completeness'), ('sleep', 'Completeness'),
                ('reuse', 'Completeness'), ('literal', 'Soundness'),
                ('drift', 'Idempotence'), ('overwrite', 'Completeness'),
                ('recursion', 'Soundness'), ('underscore', 'Soundness')]

    def run(case):
        fault, wanted = case
        with tempfile.TemporaryDirectory(prefix='.tlc-', dir=HERE) as folder:
            cwd = Path(folder)
            shutil.copy(HERE/(MODEL+'.tla'), cwd)
            cfg = original
            if wanted:
                cfg = cfg.replace('Fault = "none"', f'Fault = "{fault}"')
                cfg = re.sub(r'(?m)^INVARIANTS .+$', 'INVARIANT '+wanted, cfg)
                cfg = cfg.replace('PROPERTY Done', '')
            (cwd/(MODEL+'.cfg')).write_text(cfg)
            args = [str(java), '-XX:-UsePerfData', '-XX:+UseParallelGC',
                    '-XX:TieredStopAtLevel=1', '-XX:ActiveProcessorCount=2',
                    '-Xmx384m', '-Djava.io.tmpdir='+folder, '-Duser.home='+folder,
                    '-cp', str(jar), 'tlc2.TLC', '-workers', '1',
                    '-metadir', 'states', '-noGenerateSpecTE']
            if not wanted:
                args += ['-dump', 'all']
            p = subprocess.run(args+[MODEL], cwd=cwd, text=True, timeout=120,
                               env=dict(os.environ, HOME=folder, TMPDIR=folder),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            log = p.stdout
            if wanted:
                require(p.returncode == 12 and 'State 4:' in log and
                        f'Invariant {wanted} is violated' in log,
                        f'TLC mutant {fault}, expected violation of {wanted}\n{log[-1800:]}')
                return f'[TLC-NEG] {fault} violated {wanted}'
            n = re.search(r'([\d,]+) distinct states found, 0 states left', log)
            require(p.returncode == 0 and n and 'No error has been found' in log and
                    'Finished checking temporal properties' in log, log[-1800:])
            count = int(n[1].replace(',', ''))
            require(count == len(states), f'TLC {count} vs BFS {len(states)}')
            bfs.compare_dump((cwd/'all.dump').read_text(), states)
            return f'[TLC] {count} states match BFS exactly. Soundness, Completeness, Idempotence and Done passed.'

    with ThreadPoolExecutor(max_workers=3) as pool:
        for message in pool.map(run, [('none', None), *controls]):
            print(message)


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tools', type=Path, default=os.environ.get('TOOLS_ROOT') or DEFAULT,
                        help='tools checkout or export (TOOLS_ROOT, default %(default)s)')
    files = snapshot(parser.parse_args().tools)
    native = json.loads((HERE/'native.json').read_text())
    for path in ('lint_cases.cj', 'aggregation_probe.cj', 'replay_native.py'):
        files[path] = (HERE/path).read_text()
    digests = hashes(files)
    if native['commit'] == PIN:
        require(native['sha256'] == digests,
                'evidence/source mismatch: '+str([k for k in digests if digests[k] != native['sha256'].get(k)]))
        print('[NATIVE] Checking recorded observations against matching inputs. Use replay_native.py for a rebuild.')
        count = audit(files, native)
    else:
        print(f'[NATIVE] Recorded snapshot is at {native["commit"][:8]}; running formal BFS/SMT/TLC & anchor checks on {PIN[:8]}.')
        count = 0
    states = bfs.run()
    smt.main()
    verify_tlc(states)
    print(f'[PASS] Formal contracts and controls passed in {monotonic()-start:.2f}s. '
          f'{count} non-blocking source findings at {PIN[:8]}.')


if __name__ == '__main__':
    try:
        main()
    except (AssertionError, ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f'[FAIL] {error}')
