#!/usr/bin/env python3
"""Wave 31 external translation validation and standalone Z3 replay."""
import argparse
from concurrent.futures import ThreadPoolExecutor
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
from controls import CHIR, LLVM, SSA, LOOPS

CONTROL_COUNT = len(CHIR)+len(LLVM)+len(SSA)

ROOT = Path(__file__).resolve().parent
SDK = Path(os.getenv('CANGJIE_HOME') or '/tmp/final_stack_v5/sdk/cangjie').resolve()
CJC = Path(os.getenv('CJC') or SDK/'bin/cjc').resolve()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(names):
    if len(names) < 61 or CONTROL_COUNT < 20 or len(CHIR | LLVM | SSA) != CONTROL_COUNT:
        raise ValueError('insufficient corpus or duplicate controls')
    items = {f'smt2/{stage}/{name}.smt2': (name, stage, 'unsat')
             for name in names for stage in ('chir','llvm')}
    for name in LOOPS:
        items[f'smt2/ssa/{name}.smt2'] = (name, 'ssa', 'unsat')
    for stage, rules in [('chir', CHIR), ('llvm', LLVM), ('ssa', SSA)]:
        for key, rule in rules.items():
            if rule[0] not in names:
                raise ValueError(rule)
            items[f'smt2/controls/{key}.smt2'] = (rule[0], stage, 'sat')
    return items


def replay(base, report, names):
    expected = inventory(names)
    queries = report['queries']
    files = {p.relative_to(base).as_posix() for p in (base/'smt2').rglob('*.smt2')}
    if set(queries) != set(expected) or files != set(expected) or set(report['functions']) != set(names):
        raise ValueError(f'incomplete or unexpected inventory {files ^ set(expected)}')
    for key, attrs in expected.items():
        row = queries[key]
        if ((row['function'], row['stage'], row['expected']) != attrs or
                row['sha256'] != digest(base/key)):
            raise ValueError('query metadata or digest mismatch for '+key)

    z3_bin = shutil.which('z3')
    norm_smt = lambda s: re.sub(r'\b(bv[su](?:div|rem))_i\b', r'\1', s)

    def batch(keys):
        if not z3_bin:
            import z3 as z3py
            for key in keys:
                s = z3py.Solver()
                s.set('timeout', 10000)
                s.from_string(norm_smt((base/key).read_text()))
                res = s.check()
                if res not in (z3py.sat, z3py.unsat):
                    raise RuntimeError(f'{key} inconclusive: {res}')
                row = queries[key]
                row['status'] = str(res)
                if res == z3py.sat:
                    row['model'] = str(s.model())
            return
        # Reset the entire SMT context between files, including declarations.
        # Echo markers preserve an exact one-to-one correspondence with files.
        data = ''.join(norm_smt((base/k).read_text())+'(echo "END")\n(reset)\n' for k in keys)
        p = subprocess.run([z3_bin, '-in'], input=data, capture_output=True, text=True, timeout=10)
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
                    model = subprocess.check_output([z3_bin,'-in'], input=norm_smt((base/key).read_text())+'(get-model)\n',
                                                    text=True, timeout=8)
                    lines = model.splitlines()
                if 'define-fun' not in '\n'.join(lines[1:]):
                    raise ValueError('no witness for '+key)
                row['model'] = '\n'.join(lines[1:])

    workers = min(os.cpu_count() or 1, 8)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(batch, [sorted(expected)[i::workers] for i in range(workers)]))
    for stage in ('chir','llvm','ssa'):
        count = sum(row['status']=='unsat' for row in queries.values()
                    if row['stage']==stage and row['expected']=='unsat')
        print(f"{stage}: {count}/{len(LOOPS) if stage == 'ssa' else len(names)} proved UNSAT")
    rejected = sum(r['status']=='sat' and r['expected']=='sat' for r in queries.values())
    print(f'controls: {rejected}/{CONTROL_COUNT} rejected SAT')
    failures = [k for k, r in queries.items() if r['status'] != r['expected']]
    z3_ver = subprocess.check_output([z3_bin, '-version'], text=True).strip() if z3_bin else f"python-z3 {__import__('z3').get_version_string()}"
    report.update(functions_validated=len(names), refinements_proved=sum(
        r['status']=='unsat' for r in queries.values() if r['expected']=='unsat'),
        negative_controls_rejected=rejected, negative_controls_total=CONTROL_COUNT,
        smt2_queries_replayed=len(queries), failures=failures, passed=not failures,
        z3_cli=z3_ver)
    return failures


def findings(report):
    lines = ['# Wave 31 findings', '',
             f"Compiler `{report['compiler'].splitlines()[0]}`", '',
             f"SHA-256 `{report['compiler_sha256']}`", '',
             f"Z3 proved {report['refinements_proved']} of {2*report['functions_validated']+len(LOOPS)} "
             'refinements on unmodified compiler output. Each function has a raw to optimized '
             'CHIR check and an optimized CHIR to finalized LLVM check. '
             f'The {len(LOOPS)} loop functions also have checks after LLVM mem2reg promotion.', '']
    bugs = [k for k in report['failures'] if report['queries'][k]['expected'] == 'unsat']
    if not bugs:
        lines.extend(['No compiler discrepancy was detected within the modeled scope. '
                      'The checks cover return bits, escaping exception classes, definedness '
                      'and complete exploration. See [README.md](README.md) for assumptions.', ''])
    for k in bugs:
        row = report['queries'][k]
        lines.extend([f"## Candidate discrepancy in {row['function']} ({row['stage']})", '',
                      f"Replay with `z3 {k}`. Check the ABI and runtime assumptions before "
                      'attributing this witness to the compiler.', '', '~~~', row['model'], '~~~', ''])
    lines.extend(['## Negative controls', '',
                  f"Z3 rejected {report['negative_controls_rejected']} of "
                  f"{report['negative_controls_total']} planted target mutations. "
                  'The edits and SAT models are in [report.json](report.json). '
                  'These counterexamples concern intentionally changed code.', ''])
    return '\n'.join(lines)


def main():
    start = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument('--offline','--replay', action='store_const', dest='mode', const='offline',
                       help='verify saved .smt2 files using only Python stdlib and z3 CLI')
    group.add_argument('--live', action='store_const', dest='mode', const='live',
                       help='require cjc and regenerate proofs before replay')
    group.add_argument('--mode', choices=['offline','live'])
    mode = cli.parse_args().mode or ('live' if CJC.is_file() else 'offline')
    print(f'Wave 31 {mode}', flush=True)
    source = ROOT/'wave.cj'
    names = {m[1]:n for n, line in enumerate(source.read_text().splitlines(),1)
             if (m := re.match(r'^public func (\w+)\(', line))}
    print(f'{len(names)} new functions across both translations')
    hashes = {p.name:digest(p) for p in (source, ROOT/'controls.py')}
    if mode == 'offline':
        report = json.loads((ROOT/'report.json').read_text())
        if hashes != report['inputs']:
            raise ValueError('corpus or controls changed, regenerate in live mode')
        failures = replay(ROOT, report, names)
    else:
        from generate import generate
        with tempfile.TemporaryDirectory(prefix='.wave-', dir=ROOT) as tmp:
            work = Path(tmp)
            output = work/'suite'
            output.mkdir()
            report = generate(work, output, source.read_bytes(), names, SDK, CJC, digest)
            report['inputs'] = hashes
            failures = replay(output, report, names)
            (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
            (output/'FINDINGS.md').write_text(findings(report))
            for item in ('smt2', 'artifacts', 'report.json', 'FINDINGS.md'):
                if (ROOT/item).exists():
                    (ROOT/item).rename(work/item)
                (output/item).rename(ROOT/item)
    for k in failures:
        print('unexpected solver outcome', k, file=sys.stderr)
    print(f"{'FAIL' if failures else 'PASS'} {report['smt2_queries_replayed']} CLI replays "
          f"in {time.monotonic()-start:.2f}s")
    return int(bool(failures))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ImportError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as e:
        sys.exit('FAIL '+str(e))
