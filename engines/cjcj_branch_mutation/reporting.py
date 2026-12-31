"""Validate complete paired runs, combine source traces and gcov, and publish evidence."""
from collections import Counter
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED

from campaign import ROOT, SDK, LLVM, CHECKOUT, PLAN, SUITES, TMP, execute

LABELS = ('unit', 'formal')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentage(n, d):
    return round(100*n/d, 2) if d else None


def gcov(directory, files):
    notes = sorted(directory.glob('*.gcno'))
    if not notes or not all(f.with_suffix('.gcda').is_file() for f in notes):
        raise ValueError(f'Incomplete coverage counters in {directory}')
    rc, raw = execute(directory, [str(LLVM/'bin/llvm-cov'), 'gcov', '-b', '-c',
                                  *[p.name for p in notes]], 'llvm-cov.log')
    if rc:
        raise RuntimeError(raw[-500:])
    results = {}
    for stem in files:
        path = directory/(stem+'.cj.gcov')
        data = path.read_text()
        match = re.search(r'Runs:(\d+)', data)
        if not match or int(match[1]) < 1 or f'Source:{directory}/src/{stem}.cj' not in data:
            raise ValueError(f'Invalid source attribution or counters: {path}')
        branches = re.findall(r'^branch\s+\d+\s+(never executed|taken \d+)', data, re.M)
        taken = sum(b.startswith('taken ') and int(b.split()[1]) > 0 for b in branches)
        reached = len(branches) - branches.count('never executed')
        if not branches or not taken:
            raise ValueError(f'No recorded branch hits for {path}')
        results[stem] = dict(runs=int(match[1]), total=len(branches), executed=reached, taken=taken,
                             taken_pct=percentage(taken, len(branches)))
    return results


def control_data(snapshot, pkg):
    data = {}
    for mode in ('baseline', 'coverage', 'trace'):
        directory = snapshot/(mode+'-'+pkg)
        item = json.loads((directory/'result.json').read_text())
        for label in LABELS:
            run = item[label]
            if run['exit_code'] or not run['passed'] or run['failures']:
                raise ValueError(f'Bad control in {directory}')
            if mode != 'baseline' and sorted(run['cases']) != sorted(data['baseline'][label]['cases']):
                raise ValueError(f'Changed case selection in {directory}')
        data[mode] = item
    return data


def counts(rows):
    killed = sum(row['status'] == 'KILLED' for row in rows)
    survived = sum(row['status'] == 'SURVIVED' for row in rows)
    if not rows or len(rows) != killed + survived:
        raise ValueError('Incomplete classifications')
    return dict(total_mutants=len(rows), killed=killed, survived=survived,
                kill_rate_pct=percentage(killed, len(rows)))


def summarize_traces(rows):
    hits = [len(r['outcomes']) for r in rows]
    return dict(decisions=len(rows), reached=sum(bool(h) for h in hits), both_outcomes=hits.count(2),
                taken=sum(hits), total=2*len(rows), taken_pct=percentage(sum(hits), 2*len(rows)))


def source_hashes(directory):
    return {f.name: digest(f) for f in directory.glob('*.cj')}


def collect(snapshot, groups):
    rows, controls, coverage = [], {}, {}
    for pkg, edits in groups.items():
        data = control_data(snapshot, pkg)
        controls[pkg] = data
        original = source_hashes(snapshot/('baseline-'+pkg)/'src')
        if original != source_hashes(snapshot/('coverage-'+pkg)/'src'):
            raise ValueError(f'Coverage build has different inputs from baseline: {pkg}')
        metrics = gcov(snapshot/('coverage-'+pkg), PLAN[pkg])
        for n, file, edit in edits:
            job = f'M{n:02}'
            folder = snapshot/job
            row = json.loads((folder/'result.json').read_text())
            if (row['package'] != pkg or row['compile_exit_code'] or row['file'] != str(file)
                    or row['line'] != edit.line or row['id'] != job):
                raise ValueError(f'Wrong build in {folder}')
            mutated = folder/'src'/file.name
            if (digest(mutated) != row['mutant_sha256'] or
                    mutated.read_text() != edit.apply((snapshot/file).read_text())):
                raise ValueError(f'Mutation mismatch at {job}')
            actual = source_hashes(folder/'src')
            if actual != {**original, file.name: row['mutant_sha256']}:
                raise ValueError(f'Extra source changes at {job}')
            row['killed_by'] = []
            outcomes = set()
            for label in LABELS:
                run = row[label]
                if sorted(run.pop('cases')) != sorted(data['baseline'][label]['cases']):
                    raise ValueError(f'Incomplete case set at {job}')
                if run['exit_code']:
                    row['killed_by'].append(label)
                run.pop('hits')
                run['baseline_outcomes'] = [value for value in (False, True)
                                            if 2*n + int(value) in data['trace'][label]['hits']]
                outcomes.update(run['baseline_outcomes'])
            row['outcomes'] = sorted(outcomes)
            if bool(row['killed_by']) != (row['status'] == 'KILLED') or (row['killed_by'] and not outcomes):
                raise ValueError(f'Inconsistent status or untraced kill at {job}')
            rows.append(row)
        for stem, metric in metrics.items():
            file = Path('packages')/SUITES[pkg][0]/(stem+'.cj')
            subset = [r for r in rows if r['file'] == str(file)]
            coverage[str(file)] = dict(sha256=digest(snapshot/file), gcov=metric,
                                       sampled=summarize_traces(subset), **counts(subset))
    totals = {k: sum(x['gcov'][k] for x in coverage.values()) for k in ('total', 'executed', 'taken')}
    totals['taken_pct'] = percentage(totals['taken'], totals['total'])
    if len({(row['file'], row['line']) for row in rows}) != len(rows):
        raise ValueError('Non-distinct decisions')
    version = subprocess.check_output([SDK/'bin/cjc', '-v'], stderr=subprocess.STDOUT, text=True).strip()
    sampled = summarize_traces(rows)
    sampled['outcomes_by_group'] = {
        k: sum(len(r[k]['baseline_outcomes']) for r in rows) for k in LABELS
    }
    killed_by = Counter(tuple(r['killed_by']) for r in rows)
    return dict(**counts(rows), gcov=totals, sampled=sampled, files=coverage,
                kills_by_group={'unit_only': killed_by[('unit',)], 'formal_only': killed_by[('formal',)],
                                'both': killed_by[LABELS]},
                test_commands={'unit': ['./suite', '--no-progress', '--filter=-*.formal*'],
                               'formal': ['./suite', '--no-progress', '--filter=*.formal*']},
                TMPDIR=str(TMP),
                mutants=rows, controls=controls, run_directory=str(snapshot), checkout=str(CHECKOUT),
                compiler=version, CANGJIE_HOME=str(SDK), LLVM_VERSION='23.1',
                method='Single source edit, full target package -O0 --test builds. Separate unit and bounded formal runs. '
                       'llvm-cov gcov -b -c on clean sources. Boolean outcome tracing in separate clean builds.')


def evidence(snapshot, report, path):
    with ZipFile(path, 'w', compression=ZIP_DEFLATED) as z:
        for item in (report['mutants'] + [x for p in report['controls'].values() for x in p.values()]):
            folder = snapshot/item['id']
            for f in [*folder.glob('*.log'), *folder.glob('*.json')]:
                z.write(f, f.relative_to(snapshot))
            if 'file' in item:
                file = Path(item['file'])
                patch = difflib.unified_diff((snapshot/file).read_text().splitlines(True),
                                             (folder/'src'/file.name).read_text().splitlines(True),
                                             'a/'+str(file), 'b/'+str(file))
                z.writestr(item['id']+'/change.diff', ''.join(patch))
        for log in sorted((snapshot/'repeat').glob('M*/*.log')):
            z.write(log, log.relative_to(snapshot))
        for name in report['files']:
            file = Path(name)
            pkg = next(k for k in PLAN if file.stem in PLAN[k])
            z.write(snapshot/('coverage-'+pkg)/(file.name+'.gcov'), name+'.gcov')

# Source-level interpretation is kept separate from the executable oracles.
# Keys are immutable locations in the pinned sample, never predicted outcomes.
NOTES = {
    'CheckInternalTypeUse': {
        23: 'Check an unresolved type next to a resolved type of lower visibility.',
        32: 'The visited set prevents repeated traversal. Exercise shared type arguments and recursive aliases under a timeout. Acyclic inputs can hide the cost of removing this guard.',
        41: 'Expose a private nominal type through a public signature and verify the diagnostic.',
        130: 'Check imported public extensions separately from unmarked extensions.',
        140: 'Equivalent for the current rank mapping. The extra assignment on equality writes the same access level because each level has a distinct rank.',
        151: 'Likely redundant fast path. At INTERNAL the minimum of the member and extension ranks cannot pass the later check at line 163. A traversal counter could distinguish the extra work.',
        155: 'Use a public member from the common part with a private return type. A private member alone is screened again by its low rank.',
        163: 'Test an internal member of a public extension whose signature contains a private type. The rank boundary controls whether that signature is inspected.',
        189: 'Verify both accessible and inaccessible return types and check the reported declaration.'
    },
    'InitializationChecker': {
        609: 'Check diagnostics for a valid local declaration alongside a broken or imported node.',
        872: 'Empty constructors leave fields unset regardless of tracking. Test writes on one path and on every normal exit, including an early return.',
        926: 'Probe a constructor with a conditional assignment and an early return. Check the recorded completion state after restoring the outer scope.',
        2483: 'Pair a field initializer with an unset field and check the diagnostic location.',
        2502: 'The current common constructors all have default bodies. Include a bodyless common constructor and one already marked as checked.',
        2533: 'Exercise declaration-only compilation with compileCjd enabled. The ordinary constructor probes use the default mode.',
        2576: 'Contrast exempt common fields with ordinary fields on separate constructor exits.',
        2598: 'All tested classes are common. When no constructor is collected, the fallback at line 2456 can emit the same error on the field. Check a non-common class and assert the diagnostic location as well as its kind.'
    },
    'ConstEvaluationChecker': {
        233: 'Probe a broken declaration with a nonconstant initializer, and check for cascading errors.',
        241: 'Compare a runtime reference in an ordinary binding with the same reference in a constant.',
        301: 'The top-level checker already selects constant declarations. Test a nonconstant local binding inside a constant function and inspect context membership.',
        336: 'Check a mutable declaration in a constant function and assert its diagnostic kind.',
        739: 'Add this, super and unqualified member references in a constant constructor.',
        748: 'Test enumeration constructors and named constants independently.'
    },
    'ArenaFlatForIn': {
        77: 'Check that a function marked SKIP_ANALYSIS retains its original structured loop.',
        121: 'Inspect CONST on the new test and continuation blocks.',
        126: 'Check both inferred and explicitly supplied Boolean load types.',
        132: 'The successor tests do not assert the source kind stored in the branch payload. Check OTHER for closed ranges and FOR_IN_EXPR for the other two loop forms.',
        139: 'Check which block the true edge enters for a closed range.',
        142: 'Assert each redirected exit reaches the expected test or next group.',
        152: 'Check the generated-from-for-in annotation on a closed range and its absence on open ranges.'
    },
    'ArenaRangeAnalysis': {
        45: 'Check signed-byte rank zero and the signed to unsigned transition.',
        58: 'Test a one-bit value and distinguish an unknown index decision from an in-bounds decision.',
        59: 'Use an interval ending at signed zero and a nonempty array.',
        60: 'The prior rejection handles singleton indices equal to length. At length 4, the interval [3, 4] includes both a valid index and an invalid one. Require an undecided result, since the mutant incorrectly accepts the whole interval.',
        72: 'Include negative signed bytes whose high bits must be filled on extension.',
        107: 'Distinguish a redundant mask from a genuinely narrowing mask on a nonsingleton interval.',
        128: 'The singleton inputs cannot extend the upper bound while tying the lower one. Widen [2, 3] with [2, 4] and require the lower bound to stay at 2.',
        129: 'Widen [2, 3] with [1, 3]. The upper bound should stay at 3. A singleton cannot lower the minimum while tying the old maximum.'
    },
    'ArenaLatePasses': {
        42: 'Distinguish retained imported functions from local and detached functions.',
        620: 'Check the diagnostic kind for a PC table without a counter. A later level check can also reject that configuration.',
        624: 'Check unsupported coverage levels with and without counters.',
        628: 'Inspect an instrumented block for counter updates and the stack-depth call.'
    },
    'CHIRSplitter': {
        228: 'Insert the same function twice into one partition. Assert that the second insertion returns false and the owner list stays unique.',
        541: 'Check the early exit with both adaptive flags off. The public entry points also gate calls on those flags, which can mask this edit.',
        553: 'Use exactly 64 bodies with enough expressions to cross the work threshold.',
        559: 'Use a dominant body with at least 2000 expressions outside it but less than 15 percent of total work.',
        576: 'Use 96 optimized bodies with at least 3000 remaining expressions and three available jobs.',
        590: 'Check 128 unoptimized bodies at the 6000-expression threshold.',
        662: 'Exercise Darwin object output and threaded JSPI independently of the small-package rule.',
        690: 'Equivalent for this assignment. At equality, assigning bodyFuncCount to splitNum leaves its value unchanged.'
    }
}


def findings(report):
    rows = report['mutants']
    s, g = report['sampled'], report['gcov']
    by = Counter(tuple(r['killed_by']) for r in rows)
    controls = report['controls']
    unit, formal = [sum(c['baseline'][k]['passed'] for c in controls.values()) for k in LABELS]
    lines = ['# Compiler branch mutation results', '',
             f"**{report['killed']} of {len(rows)} mutants were killed ({report['kill_rate_pct']:.2f}%). "
             f"{report['survived']} survived.** Each mutant changes one decision at a distinct source line.",
             '',
             f"Unit cases alone caught {by[('unit',)]}, bounded probes alone caught {by[('formal',)]}, "
             f"and both caught {by[LABELS]}. The five unmodified packages passed {unit} unit cases and "
             f"{formal} bounded probes. Each mutant ran both groups for its own package.",
             '', '## Coverage', '',
             f"Across seven files, {g['taken']:,} of {g['total']:,} LLVM branch edges were taken "
             f"({g['taken_pct']:.2f}%). Among the sampled decisions, {s['reached']} were evaluated and "
             f"{s['both_outcomes']} had both outcomes. The sample covered {s['taken']} of {s['total']} "
             f"possible outcomes ({s['taken_pct']:.2f}%). Unit tests exercised {s['outcomes_by_group']['unit']} "
             f"outcomes and the probes added {s['taken']-s['outcomes_by_group']['unit']} more.",
             '', '| Source | LLVM edges taken | Sample outcomes | Killed | Survived |',
             '|---|---:|---:|---:|---:|']
    for name, f in report['files'].items():
        a, b = f['gcov'], f['sampled']
        lines.append(f"| {Path(name).name} | {a['taken']}/{a['total']} ({a['taken_pct']:.2f}%) "
                     f"| {b['taken']}/{b['total']} | {f['killed']} | {f['survived']} |")
    lines += ['', 'The SDK emitted gcov counters with `cjc --coverage`. The edge counts come from '
              '`llvm-cov gcov -b -c` on unmutated sources, including short-circuit and generated control flow. '
              'Separate builds wrapped each selected Boolean expression once and recorded the first occurrence '
              'of each outcome per test group. The targeted sample overrepresents exercised paths.',
              '', '## Surviving mutations', '',
              'Outcomes refer to the original condition. Survival shows what these tests failed to distinguish. '
              'It does not establish that a branch is dead. Equivalence arguments below apply to the specific edit.',
              '']
    for row in rows:
        if row['status'] != 'SURVIVED':
            continue
        outcomes = ' and '.join(str(x).lower() for x in row['outcomes']) or 'unreached'
        note = NOTES[Path(row['file']).stem][row['line']]
        lines += [f"### {row['id']} · `{row['file']}:{row['line']}`", '',
                  f"`{row['mutation']}` on `{' '.join(row['condition'].split())}`  ",
                  f"Observed **{outcomes}**. {note}", '']
    lines += ['## Scope and reproduction', '',
              'Run `python3 /tmp/wave29_step_abc/cjcj_branch_mutation/branch_mutator.py`. '
              'Use `--jobs 1` for serial builds. Each invocation creates a new isolated batch under '
              '`/root/cj_build/.tmp_work/cjcj_mut/`. The runner copies source, prebuilt dependencies and native '
              'shims from the checkout. It compiles all production files of the affected package with '
              '`cjc -O0 --test` and excludes its original archive from the link.',
              '',
              'The bounded probes enumerate visibility pairs, constructor field counts, constant reference flags, '
              'loop flags, signed-byte indices, join and widening cases, sanitizer settings and split partitions. '
              'They exercise the compiled implementation over finite domains. They provide no general proof of equivalence. '
              'Selected Phase5B cases and fixtures are extracted from the upstream tests so loop lowering can be tested '
              'directly and unrelated serialization helpers are unnecessary.',
              '',
              'A failing case or test error after a clean baseline counts as a kill. Incomplete runs, timeouts and '
              'compilation failures block publication. The raw rate includes potentially equivalent mutants.',
              '',
              'See `mutation_report.json` for file hashes, failing cases and outcomes by test group. '
              '`evidence.zip` contains the source diffs, command arguments, build logs, test logs and annotated gcov output.',
              '',
              'For other packages, `--scan FILE_OR_DIRECTORY` prints one JSON record per candidate. '
              '`--emit FILE INDEX` writes a single mutated file to stdout. The index is one-based within that file. '
              'The scanner handles balanced parenthesized if conditions, skips pattern bindings and uses a heuristic '
              'for generic type arguments. Compile candidates before scoring them. The default build plan and probes '
              'are specific to this checkout.', '']
    return '\n'.join(lines)


def publish(snapshot, groups):
    report = collect(snapshot, groups)
    (snapshot/'mutation_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n')
    (snapshot/'FINDINGS.md').write_text(findings(report))
    evidence(snapshot, report, snapshot/'evidence.zip')
    for name in ('mutation_report.json', 'FINDINGS.md', 'evidence.zip'):
        pending = ROOT/(snapshot.name+'-'+name)
        pending.write_bytes((snapshot/name).read_bytes())
        pending.replace(ROOT/name)
    print(json.dumps(counts(report['mutants'])), flush=True)
