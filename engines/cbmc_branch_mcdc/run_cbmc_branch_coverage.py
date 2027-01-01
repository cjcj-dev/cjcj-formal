#!/usr/bin/env python3
"""Collect source-based native coverage or bounded CBMC coverage for Suite 2."""
import sys
sys.dont_write_bytecode = True
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from suite import DEFAULT, HERE, matrix, pinned

sys.path.insert(0, str(HERE.parents[1] / 'scripts'))
from stdlib_layout import witness_root

os.environ['TMPDIR'] = os.environ.get('COVERAGE_TMPDIR', '/root/cj_build/.tmp_work')
os.environ['LC_ALL'] = 'C'
os.environ.pop('CJ_KEYLESS_DEBUG', None)
os.environ['ASAN_OPTIONS'] = 'detect_leaks=0:halt_on_error=1'
os.environ['UBSAN_OPTIONS'] = 'halt_on_error=1'
SCORE_KEYS = ('covered_branches', 'total_branches', 'covered_mcdc', 'total_mcdc')


def run(args, cwd, timeout=180, **env):
    r = subprocess.run(args, cwd=cwd, env={**os.environ, **env}, capture_output=True,
                       text=True, errors='replace', timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"{cwd.name} {args[0]} exited {r.returncode}\n{(r.stdout+r.stderr)[-1800:]}")
    return r.stdout


def score(b, n, m=0, t=0):
    return dict(covered_branches=b, total_branches=n, branch_pct=100*b/n if n else None,
                covered_mcdc=m, total_mcdc=t, mcdc_pct=100*m/t if t else None)


def combine(items):
    rows = list(items)
    return score(*(sum(r[k] for r in rows) for k in SCORE_KEYS))


def file_key(path, roots):
    p = Path(path)
    if p.suffix == '.c':
        for k, root in roots.items():
            if p.is_relative_to(root):
                return f'{k}/{p.relative_to(root)}'
    return None


def extension(build):
    driver = HERE / 'extra_harnesses' / build.source.name.removeprefix('harness_')
    if build.name == "ext_ffi/harness_tls_bio.c":
        return driver.with_name("ext_tls_bio.c")
    return driver if driver.is_file() else None


def native(build, folder, roots, driver, sanitize):
    folder.mkdir()
    src = build.source
    includes = list(build.flags)
    if driver and driver.stem in ('tar', 'tar_unix'):
        macro = '-DTAR_SRC=' if driver.stem == 'tar_unix' else '-DTK_SRC='
        index = next(i for i, flag in enumerate(includes) if flag.startswith(macro))
        includes.append('-DREAL_TAR=' + includes[index][len(macro):])
        includes[index] = f'{macro}"{driver.with_name("tar_faults.h")}"'
    if driver:
        args = 'argc, argv' if src.parent.name == 'binary_parsers' else ''
        wrapper = folder / 'extended.c'
        wrapper.write_text(f'''#define main suite_main
#include "{src}"
#undef main
#include "{driver}"
int main(int argc, char **argv) {{
    int status = suite_main({args});
    if (status == 0) extra();
    return status;
}}
''')
        src = wrapper
    flags = ['--coverage', '-fprofile-instr-generate']
    if sanitize:
        flags += ['-fsanitize=address,undefined', '-fno-sanitize-recover=all']
    run(['clang', '-std=gnu11', '-O0', '-U_FORTIFY_SOURCE', *flags, '-fcoverage-mapping',
         '-fcoverage-mcdc', *includes, *build.native, '-c', src, '-o', 'unit.o'], folder)
    if build.forbidden:
        symbols = run(['nm', '-u', 'unit.o'], folder).splitlines()
        leaked = set(build.forbidden) & {s.split()[-1].split('@')[0] for s in symbols if s.strip()}
        if leaked:
            raise RuntimeError(f'{build.name} has unmocked system calls {leaked}')
    run(['clang', *flags, 'unit.o', '-o', 'native', '-lm', '-pthread'], folder)
    run(['./native'], folder, LLVM_PROFILE_FILE='run.profraw')
    run(['llvm-profdata', 'merge', '-sparse', 'run.profraw', '-o', 'merged'], folder)
    export = run(['llvm-cov', 'export', 'native', '-instr-profile=merged'], folder)
    files, gaps, direct = {}, {}, {}
    for row in json.loads(export)['data'][0]['files']:
        key = file_key(row['filename'], roots)
        if not key:
            continue
        b, m = (row['summary'][kind] for kind in ('branches', 'mcdc'))
        files[key] = score(b['covered'], b['count'], m['covered'], m['count'])
        # Raw zero counters are useful for review. LLVM's summary is authoritative
        # because it excludes folded conditions and accounts for macro expansions.
        if not key.startswith('cbmc/'):
            direct[key] = [(*r[:4], r[4] > 0, r[5] > 0) for r in row['branches']]
        regions = [([], r) for r in row['branches']]
        for e in row['expansions']:
            regions.extend((e['source_region'][:4], r) for r in e['branches'])
        gaps[key] = [[*r[:4], ''.join(side for side, hits in zip('TF', r[4:6]) if not hits), *site]
                     for site, r in regions if not all(r[4:6])]
    if 'cbmc/' + build.name not in files or (len(files) == 1 and not model(build.name)):
        raise RuntimeError(f'{build.name} missing expected C coverage records')
    return files, gaps, direct


def model(name):
    return name.startswith(('binary_parsers/', 'cjcj_runtime_c_abi/')) or name.endswith('/harness_eh_leb128.c')


def llvm_job(i, build, work, roots, opts):
    driver = extension(build) if not opts.baseline_only else None
    base, before, sites_before = native(build, work/f'{i}-original', roots, None, opts.sanitize)
    files, gaps, sites = base, before, sites_before
    if driver:
        files, gaps, sites = native(build, work/f'{i}-extra', roots, driver, opts.sanitize)
        if base.keys() != files.keys() or any(
                base[f][k] != files[f][k] for f in files for k in ('total_branches', 'total_mcdc')):
            raise RuntimeError(f'{build.name} changed denominator')
    return dict(harness=build.name, variant=i, driver=driver.name if driver else None,
                files=files, baseline=base, zero_counters=gaps, baseline_zero_counters=before,
                direct=sites, direct_before=sites_before)


def site_union(runs, field):
    """Secondary view of unique, directly mapped production source locations."""
    tables = defaultdict(dict)
    for r in runs:
        for name, rows in r.pop(field).items():
            for line, col, end, end_col, yes, no in rows:
                for side, hit in [('T', yes), ('F', no)]:
                    key = (line, col, end, end_col, side)
                    tables[name][key] = tables[name].get(key, False) or hit
    def counts(b, n):
        return dict(covered_branches=b, total_branches=n, branch_pct=100*b/n if n else None)
    files = {name: dict(**counts(sum(table.values()), len(table)),
                        uncovered=[list(k) for k, hit in sorted(table.items()) if not hit])
             for name, table in sorted(tables.items())}
    return dict(**counts(sum(v['covered_branches'] for v in files.values()),
                         sum(v['total_branches'] for v in files.values())), files=files)


def parse_cbmc(output, criterion, roots):
    """Check the complete solver summary before filtering to C files and branch outcomes."""
    blocks = [v for v in json.loads(output) if 'goals' in v]
    if len(blocks) != 1 or criterion not in ('branch', 'mcdc'):
        raise ValueError(f'Expected a single {criterion} goal block')
    block = blocks[0]
    goals = block['goals']
    if (not goals or len(goals) != block['totalGoals'] or
            sum(g['status'] == 'satisfied' for g in goals) != block['goalsCovered']):
        raise ValueError('Empty or inconsistent CBMC coverage summary')
    files = defaultdict(lambda: [0, 0])
    gaps = defaultdict(list)
    paths = {}
    for g in goals:
        if g['status'] not in ('satisfied', 'failed'):
            raise ValueError(f'Unexpected CBMC goal status {g["status"]}')
        loc = g.get('sourceLocation', {})
        path = loc.get('file', '')
        if path not in paths:
            paths[path] = file_key(path, roots)
        key = paths[path]
        if not key:
            continue
        hits = files[key]
        if criterion == 'branch':
            if g['description'] == 'entry point':
                continue
            if not g['description'].endswith((' branch true', ' branch false')):
                raise ValueError(f'Unrecognized branch goal {g}')
        hits[1] += 1
        if g['status'] == 'satisfied':
            hits[0] += 1
        elif criterion == 'branch':
            gaps[key].append([loc.get('line'), g['goal'], g['description']])
    if not files:
        raise ValueError('No attributed CBMC goals')
    return dict(files=dict(files), uncovered=dict(gaps), goalsCovered=block['goalsCovered'],
                totalGoals=block['totalGoals'])


# Tractable coverage profile. Keep the original case selectors, and record
# any lower unwind bound explicitly. --all-cases restores every suite bound.
CAPS = {
    'branch': {'sockbuf_refcnt': 1, 'eh_leb128': 3, 'ext/utf8_fix': 3,
               'ext/json_stream': 3, 'tls_alpn': 3, 'digest_wasm': 3},
    'mcdc': {'sockbuf_refcnt': 3, 'eh_leb128': 3, 'ext/json_stream': 2,
             'ext/net_writev': 2, 'x509_der': 2, 'provider_rootca': 3,
             'digest_wasm': 3, 'tls_alpn': 1, 'ext_ffi/tls_bio': 1, 'zlib_wrapper': 1},
}


def cbmc_job(i, build, work, roots, opts, read=run):
    result = dict(harness=build.name, variant=i, scenarios_available=len(build.cases), jobs=[])
    totals = defaultdict(lambda: [0, 0, 0, 0])
    short = build.source.stem.removeprefix('harness_')
    qualified = build.source.parent.name + '/' + short
    cases = build.cases if opts.all_cases else build.cases[:1]
    for case, (bound, flags) in enumerate(cases):
        for criterion in ['branch', 'mcdc']:
            cap = CAPS[criterion].get(qualified, CAPS[criterion].get(short, bound))
            if opts.all_cases or '-DEXT_FLOAT' in build.flags or '-DEXT_WITH_RT_NET' in build.flags:
                cap = bound
            unwind = min(bound, cap)
            selectors = list(flags)
            # The tracker initializes four slots before calling any socket code.
            if not opts.all_cases and short == 'sockbuf_refcnt' and criterion == 'branch':
                selectors.extend(['--unwindset', 'reset_alloc_tracker.0:5'])
            job = dict(criterion=criterion, case=case, unwind=unwind, suite_unwind=bound, selectors=selectors)
            result['jobs'].append(job)
            cmd = [opts.cbmc, '--cover', criterion, '--json-ui', '--object-bits', '10',
                   '--unwind', str(unwind), *build.flags, *selectors, build.source]
            try:
                data = read(cmd, work, opts.timeout)
            except subprocess.TimeoutExpired:
                if criterion == 'branch':
                    raise
                job['timeout_seconds'] = opts.timeout
                continue
            parsed = parse_cbmc(data, criterion, roots)
            job.update(parsed)
            index = 0 if criterion == 'branch' else 2
            for path, (count, total) in parsed['files'].items():
                totals[path][index] += count
                totals[path][index+1] += total
    result['files'] = {path: score(*counts) for path, counts in totals.items()}
    if not model(build.name) and not any(counts[1] for f, counts in totals.items()
                                         if not f.startswith('cbmc/')):
        raise ValueError(f'{build.name} has no production records')
    return result


def aggregate(runs, field):
    by_harness, by_file = defaultdict(lambda: defaultdict(list)), defaultdict(list)
    for r in runs:
        for path, row in r[field].items():
            by_harness[r['harness']][path].append(row)
            by_file[path].append(row)
    files = {k: combine(v) for k, v in sorted(by_file.items())}
    harnesses = {}
    for name, grouped in sorted(by_harness.items()):
        rows = {k: combine(v) for k, v in sorted(grouped.items())}
        target = combine(v for k, v in rows.items() if model(name) or not k.startswith('cbmc/'))
        harnesses[name] = dict(**target, files=rows, scope='model/ABI' if model(name) else 'production')
    production = combine(v for k, v in files.items() if not k.startswith('cbmc/'))
    return dict(**production, harnesses=harnesses, files=files,
                models=combine(v for k, v in harnesses.items() if model(k)),
                all_c=combine(files.values()))


def gate(row, percent):
    return row['total_branches'] > 0 and 100 * row['covered_branches'] >= percent * row['total_branches']


def collect(opts):
    formal = opts.formal.resolve()
    lib = pinned(formal, 'std', 'cjcj-std', 'libs/std', opts.stdlib)
    x = pinned(formal, 'stdx', 'cjcj-stdx', 'src/stdx', opts.stdx)
    native_mode = opts.mode == 'llvm-cov'
    tool = 'clang' if native_mode else opts.cbmc
    version = run([tool, '--version'], HERE).splitlines()[0]
    with tempfile.TemporaryDirectory(dir=HERE, prefix='.profiles-') as tmp, witness_root(lib) as view:
        work = Path(tmp)
        roots = dict(cbmc=formal/'cbmc', stdlib=view/'stdlib', stdx=x)
        builds = list(matrix(formal, view, x, work))
        sources = set((formal/'cbmc').glob('*/harness_*.c'))
        if len(sources) != 46 or sources != {b.source for b in builds}:
            raise ValueError('Harness inventory differs from the expected 46-source matrix')
        job = llvm_job if native_mode else cbmc_job
        print(f'{version}, {len(sources)} harnesses, {len(builds)} configurations', flush=True)
        with ThreadPoolExecutor(opts.jobs) as pool:
            futures = [pool.submit(job, i, b, work, roots, opts) for i, b in enumerate(builds)]
            runs = [future.result() for future in futures]
    for build, row in zip(builds, runs):
        row['build_defines'] = [f for f in build.flags if f.startswith('-D') and '=' not in f]
    roots['stdlib'] = lib
    report = dict(mode=opts.mode, tool=version, roots={k: str(v) for k, v in roots.items()},
                  harness_count=len(sources), configuration_count=len(builds), runs=runs,
                  **aggregate(runs, 'files'))
    if native_mode:
        report['baseline'] = aggregate(runs, 'baseline')
        report['direct_site_union'] = site_union(runs, 'direct')
        report['baseline']['direct_site_union'] = site_union(runs, 'direct_before')
        report['sanitizers'] = opts.sanitize
        report['zero_counter_format'] = ['line', 'column', 'end_line', 'end_column', 'unhit_T_or_F',
                                         'optional_macro_expansion_site_as_four_coordinates']
    else:
        report['all_cases'] = opts.all_cases
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=['auto', 'cbmc', 'llvm-cov'], default='auto')
    p.add_argument('--formal', type=Path, default=DEFAULT)
    p.add_argument('--stdlib', type=Path, help='cjcj-std checkout, defaults to archived pin')
    p.add_argument('--stdx', type=Path, help='cjcj-stdx checkout, defaults to archived pin')
    p.add_argument('--cbmc', default=shutil.which('cbmc'), help='path to CBMC 6.6.0')
    p.add_argument('--jobs', type=int, default=5)
    p.add_argument('--timeout', type=int, default=240, help='seconds per CBMC job')
    p.add_argument('--all-cases', action='store_true', help='run every CBMC case at its suite bound')
    p.add_argument('--sanitize', action='store_true', help='add ASan and UBSan to native runs')
    p.add_argument('--baseline-only', action='store_true', help='omit native extensions')
    p.add_argument('--min-branch-pct', type=Fraction, help='exact percent, accepts decimal or fraction')
    p.add_argument('--output', type=Path, default=HERE / 'branch_coverage.json')
    opts = p.parse_args()
    if opts.mode == 'auto':
        opts.mode = 'cbmc' if opts.cbmc else 'llvm-cov'
    if opts.mode == 'llvm-cov' and opts.all_cases:
        p.error('--all-cases requires CBMC')
    if opts.mode == 'cbmc' and (opts.sanitize or opts.baseline_only):
        p.error('--sanitize and --baseline-only require llvm-cov')
    if opts.mode == 'cbmc' and not opts.cbmc:
        p.error('cbmc missing, supply --cbmc /path/to/cbmc')
    if opts.cbmc:
        opts.cbmc = str(Path(shutil.which(opts.cbmc) or opts.cbmc).resolve())
    Path(os.environ['TMPDIR']).mkdir(parents=True, exist_ok=True)
    if opts.min_branch_pct is None:
        opts.min_branch_pct = Fraction(18 if opts.mode == 'cbmc' else 90)
    if not 0 <= opts.min_branch_pct <= 100 or opts.jobs < 1 or opts.timeout < 1:
        p.error('invalid gate, job count or timeout')
    if not opts.output.resolve().is_relative_to(HERE):
        p.error('output must be inside the runner directory')
    result = collect(opts)
    passed = gate(result, opts.min_branch_pct)
    result['gate'] = dict(min_branch_pct=str(opts.min_branch_pct), passed=passed, scope='production C')
    with tempfile.NamedTemporaryFile(mode='w', dir=opts.output.parent, delete=False) as dest:
        json.dump(result, dest, indent=2)
        dest.write('\n')
    os.replace(dest.name, opts.output)
    print(f"{opts.mode} production C: {result['covered_branches']}/{result['total_branches']} "
          f"({result['branch_pct']:.6f}%), MC/DC {result['covered_mcdc']}/{result['total_mcdc']}, "
          f"gate >= {opts.min_branch_pct}% {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
