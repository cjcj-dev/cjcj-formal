#!/usr/bin/env python3
"""Run offline models against a cangjie-runtime checkout (read-only)."""
import argparse
from collections import Counter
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
from bfs_sort_unicode_binary import check_bfs
from sort_checks import check_sort, check_pivot_threshold
from unicode_checks import check_unicode, SOURCE

HERE = Path(__file__).resolve().parent
DEFAULT = '/root/cj_build/wt_010_stdlib'
PREFIX = 'stdlib/libs/std/'
MODEL = 'SortUnicodeBinary'


def load_sources(root):
    manifest = json.loads((HERE/'anchors.json').read_text())
    assert manifest['repo'] == 'cangjie-runtime'
    sources = {}
    count = 0
    for entry in manifest['anchors']:
        file = entry['file']
        assert file.startswith(PREFIX) and '..' not in Path(file).parts
        data = (root/file).read_text()
        sources[file[len(PREFIX):]] = data
        code = re.sub(r'/\*.*?\*/|//[^\n]*', '', data, flags=re.S)
        for name in entry['symbols']:
            if not re.search(r'\b'+re.escape(name)+r'\b', code):
                raise ValueError(f'{file} missing anchor {name}')
            count += 1
        for pattern in entry.get('patterns', []):
            if not re.search(pattern, code):
                raise ValueError(f'{file} source changed: {pattern}')
    print(f'[OK] {root} — {count} symbols in {len(sources)} files')
    return sources


def check_numeric_sources(src):
    binary = src['binary/binary.cj']
    assert binary.count('if (buffer.size < width)') == 2
    assert binary.count('let byteIndex = if (little) { i } else { width - 1 - i }') == 2
    random = src['random/random.cj']
    checked = src['overflow/checked_op.cj']
    for w in (8,16,32,64):
        for signed in (False,True):
            t = ('Int' if signed else 'UInt') + str(w)
            body = binary.split('extend '+t+' <:')[1].split('\nextend')[0]
            for order, flag in [('Big','false'),('Little','true')]:
                for verb in ('read','write'):
                    fn = verb+order+'Endian'
                    method = body.split('func '+fn+'(')[1].split('\n    }')[0]
                    if signed:
                        assert f'UInt{w}' in method and f'.{fn}(buffer)' in method
                    else:
                        assert f'{verb}Endian<{t}>(buffer,' in method and f', {flag})' in method
            for op in ('checked','wrapping','saturating'):
                file = 'checked_op_cjnative' if op == 'checked' else op+'_op'
                ext = src[f'overflow/{file}.cj'].split('extend '+t+' <:')[1].split('\nextend')[0]
                for name in ('Add','Sub','Mul','Div','Mod','Inc','Dec','Neg'):
                    args = 'this' if name in ('Inc','Dec','Neg') else 'this, y'
                    assert f'{op}{name}<{t}>({args})' in ext.split(f'func {op}{name}(')[1].split('}')[0]
                for shift, direction in [('Shl','<<'),('Shr','>>')]:
                    if op == 'checked':
                        part = checked.split(f'func checked{shift}(x: {t},')[1].split('\n}')[0]
                        assert 'None' in part and f'Some(x {direction} y)' in part
                    else:
                        part = ext.split(f'func {op}{shift}(')[1].split('\n    }')[0]
                        count = str(w-1) if op == 'saturating' else f'(y & {bin(w-1)})'
                        assert f'this {direction} {count}' in part and f'this {direction} y' in part
                    assert f'y >= {w}' in part
            part = random.split(f'func next{t}(upper: {t})')[1].split('\n    }')[0]
            var = 'next' if signed else 'r'
            cond = 'next < 0 || next > threshold' if signed else 'r > threshold'
            assert ('upper <= 0' if signed else 'upper == 0') in part
            assert f'let threshold = {t}.Max - ({t}.Max % upper + 1) % upper' in part
            assert f'while ({cond})' in part and f'return {var} % upper' in part
            assert part.count(f'{var} = next{t}()') == 2
            maximum = (1 << (w-signed))-1
            bounds = range(1,maximum+1) if w == 8 else (1,2,3,maximum//2+2,maximum-1,maximum)
            for u in bounds:
                top = maximum-(maximum%u+1)%u
                assert 0 <= top <= maximum and top+1 == ((maximum+1)//u)*u
                if w == 8:
                    buckets = Counter(r%u for r in range(-128 if signed else 0,maximum+1) if 0 <= r <= top)
                    assert len(buckets) == u and set(buckets.values()) == {(maximum+1)//u}
    print('[OK] integer codec dispatch, intrinsic wrappers, shift guards, all 8 bounded generators and exhaustive 8-bit histograms')


def tlc(expected):
    tool_dir = HERE/'.tools'
    local = tool_dir/'jre/jdk4py/java-runtime/bin/java'
    java = os.getenv('JAVA') or shutil.which('java') or (str(local) if local.is_file() else None)
    jar = os.getenv('TLA2TOOLS_JAR') or os.getenv('TLA2TOOLS')
    if not jar:
        jar = next((str(p) for p in (tool_dir/'tla2tools.jar', HERE/'tla2tools.jar',
                    Path('/usr/share/java/tla2tools.jar'), Path('/opt/tla2tools.jar')) if p.is_file()), None)
    if java and jar:
        command = [java,'-Xmx384m','-XX:+UseParallelGC','-cp',str(Path(jar).resolve()),'tlc2.TLC']
    elif shutil.which('tlc'):
        command = [shutil.which('tlc')]
    elif os.getenv('TLA2TOOLS_JAR') or os.getenv('TLA2TOOLS'):
        raise RuntimeError('TLC configured but java missing')
    else:
        print('[SKIP] TLC unavailable (set TLA2TOOLS_JAR and provide java), Python BFS completed')
        return
    with tempfile.TemporaryDirectory(dir=HERE) as scratch:
        for ext in ('.tla','.cfg'):
            shutil.copyfile(HERE/(MODEL+ext),Path(scratch)/(MODEL+ext))
        env = dict(os.environ, HOME=scratch, TMPDIR=scratch,
                   JAVA_TOOL_OPTIONS=f'-XX:-UsePerfData -Djava.io.tmpdir={scratch} -Duser.home={scratch}')
        def run_tlc(directory):
            return subprocess.run(command+['-workers','1','-metadir',directory,'-config',MODEL+'.cfg',MODEL+'.tla'],
                                     cwd=scratch, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, timeout=120)
        result = run_tlc('states')
        count = re.search(r'([0-9,]+) distinct states found, 0 states left',result.stdout)
        if result.returncode or not count or 'No error has been found' not in result.stdout:
            raise RuntimeError(result.stdout)
        assert int(count[1].replace(',','')) == expected, result.stdout
        print(f'[OK] TLC and Python BFS agree on {expected} distinct states')
        # Mutate only the temporary copy. Require a specific violated invariant,
        # never count a parse failure, a timeout or an arbitrary error as success.
        module = Path(scratch)/(MODEL+'.tla')
        original = module.read_text()
        guard = 's.k[s.i] <= s.k[s.j]'
        assert original.count(guard) == 1
        module.write_text(original.replace(guard, guard.replace('<=','<')))
        bad = run_tlc('mutant')
        if bad.returncode == 0 or 'Invariant Safety is violated' not in bad.stdout:
            raise RuntimeError('TLC merge tie mutation did not violate Safety: '+bad.stdout)
        print('[OK] TLC rejected right-first equal keys')


def main():
    if not __debug__:
        raise RuntimeError('Assertions required. Disable Python optimization.')
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stdlib', type=Path, default=Path(os.environ.get('STDLIB_ROOT',DEFAULT)),
                        help='cangjie-runtime checkout root (default STDLIB_ROOT or %(default)s)')
    root = parser.parse_args().stdlib.expanduser().resolve()
    src = load_sources(root)
    findings = []
    def report(file, line, msg):
        assert 1 <= line <= len(src[file].splitlines())
        findings.append(f'[FIND] {PREFIX}{file}:{line} {msg}')
    check_numeric_sources(src)
    check_pivot_threshold(src["sort/unstable_sort.cj"], report)
    check_unicode(src[SOURCE], report)
    for finding in findings:
        print(finding)
    budget = int(re.search(r'Budget\s*=\s*(\d+)', (HERE/(MODEL+'.cfg')).read_text())[1])
    tlc(check_bfs(budget))
    check_sort()
    sys.stdout.flush()
    subprocess.run([sys.executable, '-B', str(HERE/'check_sort_unicode_binary_smt.py')],
                   cwd=HERE, check=True, timeout=120,
                   env=dict(os.environ, TMPDIR=str(HERE)))
    print(f'[PASS] {len(findings)} non-blocking finding groups, {time.monotonic()-start:.2f}s')


if __name__ == '__main__':
    main()
