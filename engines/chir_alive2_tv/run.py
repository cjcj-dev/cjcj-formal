#!/usr/bin/env python3
"""Recompile the entire corpus, validate, inject controls, replay the queries."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import z3
from chir_tv import BRANCHES, Package, symbols, validate
from controls import CASES, mutate

ROOT = Path(__file__).resolve().parent
CJC = Path('/root/cj_build/wt_010_cjcj/target/release/bin/cjc')
HOME = Path('/tmp/final_stack_v5/sdk/cangjie')
ENV = dict(os.environ, TMPDIR='/root/cj_build/.tmp_work', CANGJIE_HOME=str(HOME))
ENV['LD_LIBRARY_PATH'] = ':'.join(filter(None, [
    str(HOME/'runtime/lib/linux_x86_64_cjnative'), str(HOME/'tools/lib'),
    ENV.get('LD_LIBRARY_PATH')]))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(side, level, phase):
    cwd = ROOT/side
    cwd.mkdir(exist_ok=True)
    binary = cwd/'tv.chir'
    binary.unlink(missing_ok=True)
    cmd = [str(CJC), '--dump-chir', '--output-type=staticlib', level,
           '--emit-chir='+phase, '../stress.cj', '-o', 'tv.chir']
    print(' '.join(cmd), flush=True)
    with (cwd/'build.log').open('w') as log:
        subprocess.run(cmd, cwd=cwd, env=ENV, check=True, stdout=log, stderr=subprocess.STDOUT)
    package = Package(binary)
    if package.phase != int(phase == 'opt') or package.name != 'tv':
        raise ValueError('unexpected package name or CHIR phase')
    stages = sorted((cwd/'tv_CHIR').glob('*.chirtxt'), key=lambda p: int(p.name.split('_')[0]))
    if not stages or not (cwd/'tv_Emit_Debug.chirtxt').is_file():
        raise ValueError('missing CHIR dump')
    return package, dict(command=cmd, sha256=digest(binary), stages=[x.stem for x in stages])


def replay(path, expected):
    result = subprocess.run(['z3', '-T:35', str(path)], cwd=ROOT, env=ENV,
                            check=True, capture_output=True, text=True)
    if result.stdout.splitlines()[0] != expected:
        raise ValueError(f'{path} did not replay as {expected}')


def findings(report):
    real = report['real_counterexamples']
    lines = [
        '# Step C-TV1 findings', '',
        f"Z3 proved {report['refinements_proved']} of {report['functions_validated']} "
        'raw -O0 to optimized -O2 CHIR refinement obligations. '
        f"It checked {report['branches_checked']} distinct reachable raw CFG branches, "
        f"{report['post_branches_checked']} optimized CFG branches and "
        f"{report['array_checks_checked']} raw array index checks. "
        'These counts exclude repeated loop visits.', '',
        '## Unmodified compiler output', '']
    if not real:
        lines += ['No real misoptimization was found in this corpus. '
                  'This result covers the modeled CHIR functions and their legal inputs. '
                  'It does not establish correctness of all optimizer passes or native code.', '']
    for bug in real:
        lines += [f"### {bug['name']} at {bug['source']}", '', '~~~json',
                  json.dumps(bug, indent=2), '~~~', '']
    lines += ['## Planted bugs', '',
              f"Z3 caught {report['neg_controls_caught']} of {len(CASES)} mutations. "
              'Each mutation changes a fresh copy of a decoded optimized function. '
              'The report contains every input model and both outcomes.', '',
              '| Control | Function | Before | Mutated |', '|---|---|---|---|']
    for case, r in report['negative_controls'].items():
        def describe(v):
            return v['status'] + (' ' + str(v['value']) if 'value' in v else '')
        if r['status'] == 'sat':
            lines.append(f"| {case} | {r['name']} | {describe(r['pre'])} | {describe(r['post'])} |")
    lines += ['', '## Evidence', '',
              'See report.json for compiler identity, SHA-256 digests, stage names, '
              'per-visit edge correspondences and Z3 models. Every saved query was replayed '
              'with the Z3 executable. See README.md for the model and limits.', '']
    (ROOT/'FINDINGS.md').write_text('\n'.join(lines))


def main():
    source = ROOT/'stress.cj'
    lines = {m[1]: f'stress.cj:{n}' for n, line in enumerate(source.read_text().splitlines(), 1)
             if (m := re.match(r'public func (\w+)\(', line))}
    compiler_sha = digest(CJC)
    version = subprocess.check_output([CJC, '--version'], env=ENV, cwd=ROOT, text=True)
    p, pre = build('pre', '-O0', 'raw')
    q, post = build('post', '-O2', 'opt')
    if digest(CJC) != compiler_sha:
        raise RuntimeError('compiler changed during compilation')
    syms = dict(symbols(p))
    if len(lines) < 40 or set(lines) != set(syms) or syms != dict(symbols(q)):
        raise ValueError('source and dumps disagree on function set')
    results, controls, real = {}, {}, []
    for name, sym in syms.items():
        path = ROOT/'smt2'/'real'/(name+'.smt2')
        r = validate(p, q, sym, output=path)
        r.update(name=name, source=lines[name], query=str(path.relative_to(ROOT)))
        replay(path, r['status'])
        results[name] = r
        if r['status'] == 'sat':
            real.append(r)
    print(f'Checked {len(results)} real pairs, {len(real)} counterexamples', flush=True)
    for case, (name, description) in CASES.items():
        sym = syms[name]
        path = ROOT/'smt2'/'controls'/(case+'.smt2')
        r = validate(p, q, sym, mutate(q, sym, case), path)
        r.update(name=name, mutation=description, source=lines[name], query=str(path.relative_to(ROOT)))
        replay(path, r['status'])
        controls[case] = r
    visits = [b for f in results.values() for b in f.get('branches', []) if b['reachable_edges']]

    def count(side, ops):
        return len({b['id'] for b in visits if b['op'] in ops and b['side'] == side})

    caught = sum(c['status'] == 'sat' for c in controls.values())
    summary = dict(functions_validated=len(results), branches_checked=count('pre', BRANCHES),
                   post_branches_checked=count('post', BRANCHES),
                   array_checks_checked=count('pre', ('Apply',)),
                   refinements_proved=len(results)-len(real), neg_controls_caught=caught,
                   neg_controls_total=len(CASES), real_misoptimizations=len(real),
                   smt2_queries_replayed=len(results)+len(controls))
    print(json.dumps(summary, indent=2))
    report = dict(summary, real_counterexamples=real, compiler=version.strip(), compiler_sha256=compiler_sha,
                  sdk=str(HOME), source_sha256=digest(source), z3_python=z3.get_version_string(),
                  z3_cli=subprocess.check_output(['z3', '-version'], env=ENV, cwd=ROOT, text=True).strip(),
                  pre=pre, post=post, functions=results, negative_controls=controls)
    (ROOT/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    findings(report)
    return int(bool(real) or caught != len(CASES) or caught < 10)


if __name__ == '__main__':
    raise SystemExit(main())
