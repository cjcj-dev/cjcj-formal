"""Build the actual package under test with selected upstream tests and bounded probes."""
from pathlib import Path
import os
import shutil
import tempfile

ROOT = Path(__file__).resolve().parent
SDK = Path(os.getenv("CANGJIE_HOME", "sdk")).resolve()
LLVM = SDK/'third_party/llvm'
CHECKOUT = Path(os.getenv('CJCJ_ROOT', ROOT.parents[1] / 'repos/cjcj')).resolve()
TMP = Path(tempfile.gettempdir())
WORK = TMP/'cjcj_mut'

# Source directory and selected upstream test files, without _test.cj.
SUITES = {
    'sema.LegalityOfUsage': ('sema/src/LegalityOfUsage', 'CheckInternalTypeUse CjmpInitialization'),
    'sema': ('sema/src', 'CjmpDeclCheck TypeCheckOverflow'),
    'chir': ('chir/src', 'ChirArena'),
    'chir.opt': ('chir/src/opt', 'ArenaOptTestHelper ArenaPhase5C ArenaRangeBits'),
    'codegen': ('codegen/src', 'ArenaCodeGenTestHelper CGPkgContext CHIRSplitterPerf CHIRSplitterCache'),
}


def stage(snapshot, pkg, dest):
    src, tests = SUITES[pkg]
    directory = snapshot/'packages'/src
    dest.mkdir(parents=True)
    selected = set(tests.split())
    if pkg == 'chir.opt':
        # Match the fixture by its helper, and reject missing or ambiguous selections.
        fixture, = [f for f in directory.glob('*Soundness_test.cj')
                    if 'func RunRangeReachability(' in f.read_text()]
        selected.add(fixture.stem.removesuffix('_test'))
    for f in directory.glob('*.cj'):
        if not f.name.endswith('_test.cj') or f.stem[:-5] in selected:
            shutil.copyfile(f, dest/f.name)

    def probe(name):
        return (ROOT/'probes'/(name+'.cj')).read_text()

    def extend(name, addition):
        path = dest/(name+'_test.cj')
        text = path.read_text().rstrip()
        if not text.endswith('}'):
            raise ValueError(f'Unexpected test class ending in {path}')
        path.write_text(text[:-1] + '\n' + probe(addition) + '}\n')

    if pkg == 'sema.LegalityOfUsage':
        extend('CjmpInitialization', 'init')
        extend('CheckInternalTypeUse', 'visibility')
    if pkg == 'sema':
        (dest/'Contract_test.cj').write_text(probe('const'))
    if pkg == 'codegen':
        extend('CHIRSplitterPerf', 'split')
    if pkg in ('chir', 'chir.opt'):
        opt = snapshot/'packages/chir/src/opt'
        # Bring only self-contained loop lowering methods and cases into the
        # target package. Other cases require test-only serialization exports.
        lines = (opt/'ArenaPhase5B_test.cj').read_text().splitlines(True)

        def section(first, last):
            return ''.join(lines[first-1:last])

        fixture = section(17, 26) + section(146, 181) + section(203, 209)
        if pkg == 'chir':
            helper = (opt/'ArenaOptTestHelper_test.cj').read_text()
            (dest/'ArenaOptTestHelper_test.cj').write_text(
                helper.replace('package cjcj::chir.opt', 'package cjcj::chir').replace('import cjcj::chir.*', ''))
            text = 'package cjcj::chir\n' + section(6, 8) + fixture + section(300, 354) + probe('flat')
        else:
            text = (section(1, 3) + section(6, 8) + section(10, 10) + section(14, 14)
                    + fixture + section(2434, 2457) + section(2820, 2867))
            (dest/'Contract_test.cj').write_text(probe('opt'))
        (dest/'LoopLowering_test.cj').write_text(text + '\n}\n')


def command(pkg, snapshot, coverage=False):
    deps = snapshot/'deps'
    shim = snapshot/'runtime_shim'
    names = ('basic ast option lex utils parse flatbuffers mangle incremental_compilation '
             'sema.Interop modules macro_pkg conditional_compilation sema chir lltext').split()
    if pkg == 'sema.LegalityOfUsage':
        names.append('sema.FFI')
    if pkg in ('chir.opt', 'codegen'):
        names.extend(['chir.bchir', 'chir.ser'])
    if pkg == 'codegen':
        names.append('chir.opt')
    libs = [deps/f'lib{name}@cjcj.a' for name in names if name != pkg]
    if pkg == 'codegen':
        libs.extend([shim/'cjselfhost_llvmshim.o', shim/'cjc_llvm_backend.o', shim/'libcjcj-llvm-passes.a',
                     LLVM/'lib/libLLVM.so.23.1', '-lstdc++'])
    libs.extend([shim/'cjc_runtime_config.o', shim/'libcjselfhost_support.a'])
    return [str(SDK/'bin/cjc'), '-j', '4', '-O0', '-Woff', 'unused', '--test',
            *(['--coverage'] if coverage else []), '-p', 'src', '--import-path', str(deps),
            '--link-options', ' '.join(map(str, libs)), '-o', 'suite']

# The plan is a sample of distinct source decisions. Require an actual parsed
# candidate at the stated line. For repeated operators use the first one.
PLAN = {
    'sema.LegalityOfUsage': {
        'CheckInternalTypeUse': {23:'negate', 32:'remove guard', 41:'force false', 130:'||',
                                 140:'<', 151:'<=', 155:'&&', 163:'>', 189:'negate'},
        'InitializationChecker': {609:'force true', 872:'==', 926:'!=', 2483:'negate',
                                   2502:'||', 2533:'remove guard', 2576:'||', 2598:'force false'}},
    'sema': {'ConstEvaluationChecker': {233:'force false', 241:'negate', 301:'remove guard',
                                         336:'force false', 739:'&&', 748:'||'}},
    'chir': {'ArenaFlatForIn': {77:'remove guard', 121:'negate', 126:'==', 132:'==',
                                139:'force false', 142:'==', 152:'force false'}},
    'chir.opt': {
        'ArenaRangeAnalysis': {45:'>=', 58:'<=', 59:'<', 60:'<', 72:'!=', 107:'||', 128:'<', 129:'>'},
        'ArenaLatePasses': {42:'==', 620:'&&', 624:'||', 628:'force false'}},
    'codegen': {'CHIRSplitter': {228:'remove guard', 541:'&&', 553:'<', 559:'||',
                                 576:'>=', 590:'>=', 662:'||', 690:'>'}}
}

import concurrent.futures
import hashlib
import json
import re
import subprocess
import time

TRACE = """
import std.sync.AtomicInt64
private let decisionSeen = Array<AtomicInt64>(256, { _ => AtomicInt64(0) })
func observeDecision(id: Int64, result: Bool): Bool {
    let side = 2 * id + (if (result) { 1 } else { 0 })
    if (decisionSeen[side].fetchAdd(1) == 0) { println("BRANCH-HIT-${side}-END") }
    return result
}
"""


def snapshot_sources(dest):
    for folder in ('packages', 'runtime_shim'):
        shutil.copytree(CHECKOUT/folder, dest/folder)
    deps = dest/'deps'
    deps.mkdir()
    for f in (CHECKOUT/'target/release').glob('*@cjcj/*'):
        if f.suffix in ('.a', '.cjo'):
            shutil.copyfile(f, deps/f.name)


def plans(snapshot, discover):
    groups = {}
    n = 0
    for pkg, files in PLAN.items():
        jobs = []
        for stem, selected in files.items():
            path = Path('packages') / SUITES[pkg][0] / (stem+'.cj')
            text = (snapshot/path).read_text()
            candidates = list(discover(text))
            for line, kind in selected.items():
                match = [e for e in candidates if e.line == line and e.kind == kind]
                if not match:
                    raise ValueError(f'No {kind} edit at {path}:{line}')
                n += 1
                jobs.append((n, path, match[0]))
        groups[pkg] = jobs
    if not 40 <= n <= 60:
        raise ValueError('Campaign size outside requested range')
    return groups


def execute(directory, cmd, log, timeout=300):
    with (directory/log).open('w') as f:
        out = subprocess.run(cmd, cwd=directory, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
    return out.returncode, re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]', '', (directory/log).read_text(errors='replace'))


def test(directory, label):
    selection = '*.formal*' if label == 'formal' else '-*.formal*'
    rc, out = execute(directory, ['./suite', '--no-progress', '--filter='+selection], label+'.log', 90)
    cases = re.findall(r'\[\s*(PASSED|FAILED|ERROR)\s*\] CASE: (\S+)', out)
    summary = re.search(r'Summary: TOTAL: (\d+)\s+PASSED: (\d+), SKIPPED: (\d+), ERROR: (\d+)\s+FAILED: (\d+)', out)
    if not summary or not cases:
        raise RuntimeError(f'Incomplete {label} run: {directory}, exit {rc}, {out[-300:]}')
    total, passed, skipped, errors, failed = map(int, summary.groups())
    if total-skipped != len(cases) or passed+errors+failed != len(cases) or bool(rc) != bool(errors+failed):
        raise RuntimeError(f'Inconsistent {label} results: {directory}, exit {rc}, {out[-350:]}')
    return dict(exit_code=rc, passed=passed, failed=failed, errors=errors,
                failures=[name for result, name in cases if result != 'PASSED'],
                cases=[name for _, name in cases],
                hits=sorted(set(map(int, re.findall(r'BRANCH-HIT-(\d+)-END', out)))))


def build(snapshot, pkg, mode, edits):
    start = time.monotonic()
    job = f'M{edits[0][0]:02}' if mode == 'mutant' else mode+'-'+pkg
    directory = snapshot/job
    print('Building', job, pkg, flush=True)
    src = directory/'src'
    stage(snapshot, pkg, src)
    info = dict(id=job, package=pkg)
    if mode == 'mutant':
        n, path, edit = edits[0]
        f = src/path.name
        original = f.read_text()
        mutated = edit.apply(original)
        if original == mutated or original != (snapshot/path).read_text():
            raise ValueError('Invalid source change')
        f.write_text(mutated)
        info.update(file=str(path), **edit.describe(original),
                    mutant_sha256=hashlib.sha256(f.read_bytes()).hexdigest())
    elif mode == 'trace':
        (src/'Observe.cj').write_text('package cjcj::'+pkg+'\n'+TRACE)
        for n, path, edit in reversed(edits):
            f = src/path.name
            text = f.read_text()
            a, b = edit.cond_start, edit.cond_end
            f.write_text(text[:a]+f'observeDecision({n}, ('+text[a:b]+'))'+text[b:])
    cmd = command(pkg, snapshot, mode == 'coverage')
    (directory/'command.json').write_text(json.dumps(cmd))
    rc, out = execute(directory, cmd, 'compile.log', 600)
    if rc:
        raise RuntimeError(f'Compilation failed for {job} (exit {rc}): {directory}\n{out[:550]}')
    info['compile_exit_code'] = rc
    for label in ('unit', 'formal'):
        info[label] = test(directory, label)
    killed = any(info[label]['exit_code'] for label in ('unit', 'formal'))
    if mode != 'mutant' and killed:
        raise RuntimeError(f'Failed control {directory}: {info}')
    if mode == 'mutant':
        info['status'] = 'KILLED' if killed else 'SURVIVED'
    info['seconds'] = round(time.monotonic()-start, 2)
    (directory/'result.json').write_text(json.dumps(info, indent=2))
    print(job, info.get('status', 'PASS'), info['seconds'], 's', flush=True)
    return info


def run(discover, jobs):
    if WORK.resolve() != WORK:
        raise RuntimeError('Scratch path must not be symlinked')
    WORK.mkdir(parents=True, exist_ok=True)
    os.environ.update(TMPDIR=str(TMP), CANGJIE_HOME=str(SDK), LLVM_VERSION='23.1',
                      PATH=f'{SDK}/bin:{SDK}/tools/bin:'+os.environ['PATH'],
                      LD_LIBRARY_PATH=':'.join(str(SDK/p) for p in (
                          'runtime/lib/linux_x86_64_cjnative', 'lib/linux_x86_64_cjnative',
                          'tools/lib', 'third_party/llvm/lib')))
    snapshot = Path(tempfile.mkdtemp(prefix='batch-', dir=WORK))
    os.chdir(snapshot)
    print('Isolated run', snapshot, flush=True)
    snapshot_sources(snapshot)
    groups = plans(snapshot, discover)
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        controls = [pool.submit(build, snapshot, pkg, 'baseline', edits) for pkg, edits in groups.items()]
        for task in controls:
            task.result()
        # Interleave package builds so the expensive backends are spread out.
        tasks = []
        for mode in ('coverage', 'trace'):
            for pkg, edits in groups.items():
                tasks.append(pool.submit(build, snapshot, pkg, mode, edits))
        for i in range(max(map(len, groups.values()))):
            for pkg, edits in groups.items():
                if i < len(edits):
                    tasks.append(pool.submit(build, snapshot, pkg, 'mutant', [edits[i]]))
        errors = []
        for task in concurrent.futures.as_completed(tasks):
            if task.exception():
                print(task.exception(), flush=True)
                errors.append(task.exception())
        if errors:
            raise RuntimeError(f'{len(errors)} build or test errors. See {snapshot}') from errors[0]
    from reporting import publish
    publish(snapshot, groups)
