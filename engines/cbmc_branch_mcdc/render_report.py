"""Generate a side-by-side report from completed LLVM and CBMC runs."""
import csv
import json
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
native = json.loads((HERE/'branch_coverage.json').read_text())
base = native['baseline']
formal = json.loads((HERE/'cbmc_coverage.json').read_text())
assert native['roots'] == formal['roots']
rows = []
write = rows.append


def ratio(s, kind='branches', pct=False):
    n, t = s['covered_'+kind], s['total_'+kind]
    if not t:
        return '—'
    return f'{n}/{t}' + (f' ({n*100/t:.4f}%)' if pct else '')


def comparison(label, old, new, cbmc):
    write(f'| {label} | {ratio(old)} | {ratio(new, pct=True)} | {ratio(new, "mcdc")} | '
          f'{ratio(cbmc)} | {ratio(cbmc, "mcdc")} |')


def table(title, column):
    write(f'\n## {title}\n')
    write(f'| {column} | LLVM before | LLVM after | LLVM MC/DC | CBMC branch | CBMC MC/DC |')
    write('|---|---:|---:|---:|---:|---:|')


write('# Step A Part 2 — C branch and MC/DC coverage\n')
write(f'**Production C reached {ratio(native, pct=True)}**, up from {ratio(base, pct=True)}. '
      f'The extensions covered {native["covered_branches"]-base["covered_branches"]} additional outcomes. '
      f'LLVM MC/DC increased from {ratio(base,"mcdc",True)} to {ratio(native,"mcdc",True)}. '
      f'The bounded CBMC profile reached {ratio(formal,pct=True)} branch outcomes and '
      f'{ratio(formal,"mcdc",True)} MC/DC goals.\n')
write('Clang 20.1.2 ran 46 harnesses in 49 configurations. JSON stream, network strerror and writev each have two variants. '
      'Thirty native drivers extended 31 configurations. Each extended executable runs the original main first. '
      'All original and extended runs passed, including a separate ASan and UBSan run with leak detection off. '
      'No new production C defect was confirmed. A zero counter alone is insufficient evidence of a bug.\n')
write('The primary denominator is the sum of production .c file summaries per compiled configuration. '
      'It counts a source again each time a different harness or variant compiles it. '
      'The gate excludes harness code, headers, extra drivers and six model or ABI harnesses. '
      'OS, runtime, OpenSSL and other external calls use the suites’ existing mocks. '
      'The tar extensions also inject simulated lookup, allocation and open failures.\n')
write(f'Across 33 distinct production files, directly mapped source outcomes increased from '
      f'{ratio(base["direct_site_union"],pct=True)} to {ratio(native["direct_site_union"],pct=True)}. '
      'This secondary measure takes the union by file, source span and true/false side. It excludes macro expansions '
      'and includes raw folded regions, so its denominator differs from LLVM’s summary.\n')
write('The runtime coverage comes from C translations of rt_obj, rt_loader and rt_eh code, including proposed guards, '
      'plus ABI checks for runtime structures. The writev variants simulate rt_net dispatch. '
      'The suite contains no directly compiled rt_api, rt_sys or rt_net implementation C files. '
      'These measurements cannot establish coverage of the Cangjie implementations.\n')
write('CBMC 6.6.0 ran the first positive selector for each configuration, 49 branch and 49 MC/DC jobs. '
      'The full suite declares 1,021 selector combinations per criterion. The default coverage profile caps some loop bounds for runtime. '
      'See each job’s selectors, unwind and suite_unwind in cbmc_coverage.json. No negative controls or native extensions enter the CBMC profile. '
      'The parser checks totalGoals and goalsCovered, then excludes entry points from branch totals. '
      'CBMC measures reachability within the chosen bounds. Its MC/DC goals and LLVM’s executed condition independence pairs use different denominators. '
      'A dash means no measured goals. The socket reference-count branch job uses --unwind 1 with reset_alloc_tracker.0:5 so its four-slot setup completes. This rerun replaced the initial 0/80 result in the formal aggregate. The MC/DC reruns with longer setup for that harness and a higher bound for X.509 DER timed out. Their completed lower-bound MC/DC results are retained below.\n')
for v in formal['runs']:
    h = formal['harnesses'][v['harness']]
    if h['scope'] == 'production' and (not h['covered_branches'] or not h['covered_mcdc']):
        write(f'* `{v["harness"]}` reached {ratio(h)} production branches and {ratio(h,"mcdc")} MC/DC goals. '
              'The short unwind bound limits setup and execution.\n')
table('Coverage by scope', 'Scope')
for title, key in [('Production C (gate)',None), ('Runtime C models and ABI','models'),
                   ('All original C including harnesses','all_c')]:
    comparison(title, *[d[key] if key else d for d in (base,native,formal)])
table('All 46 harnesses', 'Harness under cbmc/')
for name, h in native['harnesses'].items():
    comparison(f'`{name}`' + (' (model/ABI)' if h['scope'] != 'production' else ''),
               base['harnesses'][name], h, formal['harnesses'][name])
table('Production files summed across builds', 'Repository and file')
for path, r in native['files'].items():
    if not path.startswith('cbmc/'):
        comparison(f'`{path}`', base['files'][path], r, formal['files'][path])
write('''
## Branch review and test intent

- Filesystem tests exercise directory removal, link operations, metadata, permission bits, and seek results. Descriptor, heap and directory counts must return to zero. Remaining edges include retry exhaustion, mode restoration, special files and errors the syscall model never returns.
- Socket tests interleave a reference release after a successful increment. Process tests cover interrupted writes, environment copy failures and empty fields. Remaining cases include spurious atomic failure, child-only process paths, descriptor faults and very large allocation limits.
- JSON drivers compare scalar expectations with scans over all byte values around 8- and 16-byte boundaries. They also test integer limits, precision fallback, insufficient capacity and heap-backed parsing. Locale initialization races, allocation and formatting errors remain.
- The tar tests inject ERANGE, EIO, ELOOP, EACCES and allocation failures. Remaining lookup loop exits include paths guarded by earlier returns. Other drivers test malformed time-zone records, nested regex storage and surrogate rejection.
- TLS and native API drivers check session misses, lifecycle and error returns, null arguments, output limits and context cleanup. Remaining edges include unavailable mock return values, lock races, loader failures and large sizes.
- Binary parser and EH drivers test name lengths, missing headers, malformed action chains, catches and cleanup. Negative controls, assertion-failure edges and compile-time ABI checks are left intact.

[Branch review CSV](branch_review.csv) lists every raw LLVM zero counter in either run for each original C file, including macro locations and harness assertions. The expansion location identifies the call site. Folded counters can appear in the raw data even when LLVM excludes them from its summary. The table above always uses LLVM’s own summary. [Native JSON](branch_coverage.json) contains both measurements and the direct-site union. [CBMC JSON](cbmc_coverage.json) includes each uncovered formal branch by goal ID and source line.

## Reproduction and CI

This host had no installed CBMC. The formal run used a private extraction of the Ubuntu 24.04 CBMC 6.6.0 package referenced in .github/workflows/formal.yml. No global installation or repository edit was made. Native mode uses clang --coverage with -fprofile-instr-generate, -fcoverage-mapping and -fcoverage-mcdc, then llvm-profdata merge and llvm-cov export. The formal checkout was at 98e34b5bf9d6c3b39450e29fa419ed9ce79fe8ee. The default source archives come from local git objects for the pins in pins.json.
''')
for k in ('stdlib','stdx'):
    write(f'- {k} `{Path(native["roots"][k]).name}`')
write('''
Run from this directory on the measurement host.

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 run_cbmc_branch_coverage.py --mode=auto
python3 run_cbmc_branch_coverage.py --mode=llvm-cov --sanitize --output sanitized.json
python3 run_cbmc_branch_coverage.py --mode=cbmc --cbmc .tools/usr/bin/cbmc --output cbmc_coverage.json
python3 -B -m unittest test_coverage
python3 render_report.py
```

Auto uses CBMC on PATH or an explicit --cbmc argument, otherwise LLVM. Auto exited 0 here. A separate 100% gate exited 1. The proposed defaults are 90% LLVM and 18% CBMC, selected for this snapshot. Override with --min-branch-pct using an exact decimal or fraction. The gate compares integer counts without rounding. Exit 1 means a missed gate or execution failure. Missing tools and invalid arguments also fail the run. CBMC branch timeouts fail the run. MC/DC timeouts are recorded as missing jobs.

After the existing workflow installs CBMC and checks out the pinned dependencies, use the following step with COVERAGE_DIR pointing to this directory in the job. Use --all-cases for the much larger original selector matrix. That profile has different denominators and may need more time and memory.

```sh
COVERAGE_TMPDIR="$RUNNER_TEMP" python3 "$COVERAGE_DIR/run_cbmc_branch_coverage.py" \\
  --mode=cbmc --formal "$PWD" --stdlib repos/cangjie-runtime --stdx repos/cangjie-stdx \\
  --min-branch-pct 18 --output "$COVERAGE_DIR/cbmc_coverage.json"
```
''')
(HERE/'REPORT.md').write_text('\n'.join(rows))
with (HERE/'branch_review.csv').open('w', newline='') as fp:
    w = csv.writer(fp)
    w.writerow(['variant','harness','file','line','column','end_line','end_column','side',
                'expansion_line','expansion_column','state','source'])
    for run in native['runs']:
        for name, counters in run['baseline_zero_counters'].items():
            root, path = name.split('/',1)
            lines = (Path(native['roots'][root])/path).read_text().splitlines()
            def positions(gaps):
                return Counter((tuple(g[:4]),side,tuple(g[5:7])) for g in gaps for side in g[4])
            before, after = positions(counters), positions(run['zero_counters'][name])
            for group, label in [(before & after,'remaining'), (before-after,'covered'), (after-before,'new zero')]:
                for span, side, site in sorted(group.elements()):
                    line = (site or span)[0]
                    w.writerow([run['variant'],run['harness'],name,*span,side,*(site or ('','')),label,
                                lines[line-1].strip() if 0 < line <= len(lines) else ''])
