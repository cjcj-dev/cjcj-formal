#!/usr/bin/env python3
"""Compile the corpora, verify both IR stages, and test valid LLVM mutations."""
from collections import Counter
from difflib import unified_diff
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
from chir_llvm_tv import Chir, LLVM, validate, require, z

ROOT = Path(__file__).resolve().parent
SDK = Path('/tmp/final_stack_v5/sdk/cangjie')
CJC = Path('/root/cj_build/wt_010_cjcj/target/release/bin/cjc')
TOOLS = SDK / 'third_party/llvm/bin'
ENV = dict(os.environ, TMPDIR='/root/cj_build/.tmp_work', CANGJIE_HOME=str(SDK))
ENV['PATH'] = f"{SDK}/bin:{SDK}/tools/bin:" + ENV['PATH']
ENV['LD_LIBRARY_PATH'] = ':'.join([str(SDK / d) for d in
    ('runtime/lib/linux_x86_64_cjnative', 'lib/linux_x86_64_cjnative', 'tools/lib')]
    + [ENV.get('LD_LIBRARY_PATH', '')])
ART = ROOT / 'artifacts'
MODES = {'tv': 'wrapping', 'checked': 'throwing'}


def command(args, cwd=ROOT, data=None):
    p = subprocess.run(args, cwd=cwd, env=ENV, input=data, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    if p.returncode:
        raise RuntimeError(f'{args} exited {p.returncode}\n{p.stdout}')
    return p.stdout.strip()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compile_module(pkg, mode):
    target = ART / pkg
    target.mkdir(parents=True, exist_ok=True)
    src = ROOT / (pkg + '.cj')
    args = [str(CJC), src.name, '--dump-chir', '--dump-ir', '--output-type=staticlib',
            '--save-temps', '.', '-O2', '--int-overflow', mode]
    with TemporaryDirectory(dir=ROOT, prefix='compile-') as work:
        temp = Path(work)
        shutil.copyfile(src, temp / src.name)
        log = command(args, temp)
        dumps = list((temp / (pkg+'_CHIR')).glob('*.chirtxt'))
        final = max(dumps, key=lambda p: int(p.name.split('_')[0]))
        require(final.name.endswith('_CFFIFuncWrapper.chirtxt'), final.name)
        ll, = (temp / (pkg+'_IR/0_FinalizedIR')).glob('*.ll')
        for source, dest in [(final, 'final.chirtxt'), (ll, 'final.ll'), (temp / (pkg+'.bc'), 'original.bc')]:
            shutil.copyfile(source, target / dest)
    command([TOOLS/'llvm-as', 'final.ll', '-o', os.devnull], target)
    command([TOOLS/'opt', '-S', '-passes=mem2reg', 'final.ll', '-o', 'mem2reg.ll'], target)
    ch = Chir((target/'final.chirtxt').read_text())
    # Source inventory is only a coverage assertion, never an oracle for results.
    source = src.read_text()
    expected = re.findall(r'^public func (\w+)\(', source, re.M)
    expected += [name+'.init' for name in re.findall(r'^public struct (\w+)', source, re.M)]
    require(Counter(expected) == Counter(ch.functions.keys()), f'inventory mismatch {expected}')
    info = dict(package=pkg, mode=mode, command=args, log=log, chir_dump=final.name,
                llvm_dump=ll.name, source_sha256=digest(src),
                hashes={p.name: digest(p) for p in sorted(target.iterdir()) if p.is_file()},
                functions=expected)
    return ch, info


# Each replacement edits exactly one function in a complete compiler-produced
# module. Check the resulting module with the SDK assembler before querying Z3.
MUTATIONS = [
    ('signed widening', 'wide', 'sext i8 %x to i64', 'zext i8 %x to i64'),
    ('unsigned widening', 'widenU', 'zext i16 %x to i64', 'sext i16 %x to i64'),
    ('signed comparison', 'less', 'icmp slt', 'icmp ult'),
    ('unsigned comparison', 'lessU', 'icmp ult', 'icmp slt'),
    ('signed shift', 'right', 'ashr i32', 'lshr i32'),
    ('unsigned shift', 'rightU', 'lshr i16', 'ashr i16'),
    ('truncated width', 'narrow', '%sextortrunc = trunc i64 %x to i8',
     '%tiny = trunc i64 %x to i4\n  %sextortrunc = zext i4 %tiny to i8'),
    ('struct offset', 'field', 'ptr %x, i32 0, i32 1', 'ptr %x, i32 0, i32 0'),
    ('nested offset', 'deep', 'ptr %field, i32 0, i32 2', 'ptr %field, i32 0, i32 0'),
    ('tuple offset', 'pair', 'ptr %x, i32 0, i32 1', 'ptr %x, i32 0, i32 0'),
    ('alignment', 'field', 'load i64, ptr %field, align 1', 'load i64, ptr %field, align 16'),
    ('inverted branch', 'choose', 'br i1 %LT, label %bb3, label %bb4', 'br i1 %LT, label %bb4, label %bb3'),
    ('switch targets', 'many', 'i64 0, label %bb3\n    i64 1, label %bb4',
     'i64 0, label %bb4\n    i64 1, label %bb3'),
    ('phi input', 'many', '[ 90, %bb3 ]', '[ 87, %bb3 ]'),
    ('enum discriminant', 'tokenKind', '%0 = load i32, ptr %x',
     '%tagptr = getelementptr i8, ptr %x, i32 1\n  %0 = load i32, ptr %tagptr'),
    ('enum payload', 'token', '%enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 4',
     '%enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 3'),
    ('Option payload', 'optInt', 'ptr %x, i32 0, i32 1', 'ptr %x, i32 0, i32 0'),
    ('Option niche', 'optRef', '%0 = icmp eq ptr addrspace(1)', '%0 = icmp ne ptr addrspace(1)'),
    ('wrapping poison', 'addByte', 'add i8 %x, %y', 'add nsw i8 %x, %y'),
    ('wrong multiply', 'product', 'mul i64 %x, %y', 'add i64 %x, %y'),
    ('signed division', 'quotient', 'sdiv i32', 'udiv i32'),
    ('division minimum', 'quotient', 'store i32 -2147483648', 'store i32 2147483647'),
    ('overshift guard', 'rightU', 'icmp uge i64 %y, 16', 'icmp ugt i64 %y, 16'),
    ('checked addition', 'sum', '@llvm.sadd.with.overflow.', '@llvm.uadd.with.overflow.'),
    ('checked narrowing', 'size', 'icmp sle i64 %x, 32767', 'icmp sle i64 %x, 32766'),
]


def mutate(modules):
    results = []
    patches = ART / 'mutations'
    patches.mkdir(exist_ok=True)
    for index, (bug, name, old, new) in enumerate(MUTATIONS, 1):
        pkg, = [pkg for pkg, (ch, _, _) in modules.items() if name in ch.functions]
        ch, stages, _ = modules[pkg]
        stage = 'mem2reg' if bug == 'phi input' else 'final'
        text, ll = stages[stage]
        symbol = ch.functions[name][0]
        body = ll.functions[symbol][2]
        require(body.count(old) == 1, (bug, old))
        # Match the exact definition, even when multiple functions have equal bodies.
        header = re.search(r'^define [^\n]*' + re.escape(symbol) + r'\([^\n]+\n', text, re.M)
        pos = header.end()
        require(text.startswith(body, pos), name)
        changed = text[:pos] + body.replace(old, new) + text[pos+len(body):]
        command([TOOLS/'llvm-as', '-', '-o', os.devnull], data=changed)
        diff = unified_diff(text.splitlines(True), changed.splitlines(True),
                            fromfile=f'{pkg}/{stage}.ll', tofile=f'{name}.mutant.ll')
        patch = patches/f'{index:02}-{name}.diff'
        patch.write_text(''.join(diff))
        result = validate(ch, LLVM(changed), name, MODES[pkg])
        failures = result['failures']
        # Prefer a concrete pair of differing values over a structural difference.
        order = ['result', 'exceptions', 'LLVM definedness', 'memory']
        example = min(failures, key=lambda x: order.index(x['obligation'])
                      if x['obligation'] in order else len(order), default=None)
        results.append(dict(bug=bug, function=name, stage=stage, package=pkg, llvm_as='valid',
                            patch=str(patch.relative_to(ROOT)), rejected=bool(failures),
                            failed_checks=[f['obligation'] for f in failures], counterexample=example))
    return results


def summarize(rows):
    ops = Counter()
    for r in rows:
        ops.update(r['instructions'])
    return dict(functions=len(rows), proved=sum(r['status']=='proved' for r in rows),
                core_proved=sum(not r['failures'] for r in rows),
                llvm_blocks=sum(r['llvm_blocks'] for r in rows),
                edges=sum(len(r['edges']) for r in rows),
                infeasible_edges=sum(list(r['edges'].values()).count('infeasible') for r in rows),
                edge_mismatches=sum(k.startswith('edge ') and v=='sat' for r in rows for k,v in r['checks'].items()),
                obligations=dict(Counter(v for r in rows for v in r['checks'].values())), instructions=dict(ops))


def recognized(r):
    if r['failures']:
        return False
    if not r['diagnostics']:
        return True
    return (r['function'] == 'leftU' and r['diagnostic_count_interval'] == [128, 255]
            and {d['obligation'] for d in r['diagnostics']} == {
                'edge shift.overshift true -> shift.negative',
                'edge shift.overshift false -> shift.too.large', 'arithmetic diagnostic'}
            and all(d['llvm']['message'] == 'Overshift: Negative shift count!' for d in r['diagnostics']))


def main():
    ART.mkdir(exist_ok=True)
    modules = {}
    records = {'final': [], 'mem2reg': []}
    for pkg, mode in MODES.items():
        print(f'Compiling {pkg}.cj ({mode})', flush=True)
        ch, info = compile_module(pkg, mode)
        stages = {}
        for stage, rows in records.items():
            text = (ART/pkg/(stage+'.ll')).read_text()
            ll = LLVM(text)
            stages[stage] = text, ll
            require({fn[0] for fn in ch.functions.values()} == set(ll.functions), 'LLVM inventory')
            for name in ch.functions:
                rows.append(dict(package=pkg, **validate(ch, ll, name, mode)))
        modules[pkg] = (ch, stages, info)
    totals = {stage: summarize(rows) for stage, rows in records.items()}
    required = set('icmp br switch phi sext zext trunc add sub mul sdiv udiv shl ashr lshr getelementptr load'.split())
    require(required <= totals['mem2reg']['instructions'].keys(), 'lost opcode coverage')
    print('Assembling and checking mutated modules', flush=True)
    controls = mutate(modules)
    rejected = sum(c['rejected'] for c in controls)
    ok = (totals['final']['functions'] >= 30 and rejected == len(controls) >= 10
          and all(recognized(r) for rows in records.values() for r in rows))
    report = dict(step='C-TV2', suite_passed=ok, compiler=command([CJC, '-v']),
                  compiler_path=str(CJC), sdk=str(SDK), tmpdir=ENV['TMPDIR'],
                  llvm=command([TOOLS/'llvm-as', '--version']), z3=z.get_version_string(),
                  promotion='opt -S -passes=mem2reg final.ll -o mem2reg.ll',
                  modules=[m[2] for m in modules.values()], summary=totals,
                  negative_controls=dict(total=len(controls), rejected=rejected, tests=controls),
                  results=records)
    (ROOT/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    for stage, total in totals.items():
        print(f"{stage}: {total['core_proved']}/{total['functions']} core refinements, "
              f"{total['proved']} including diagnostics, {total['edges']} edges, "
              f"{total['edge_mismatches']} mismatched edges")
    print(f'{rejected}/{len(controls)} valid mutations rejected with Z3 witnesses')
    for row in records['final']:
        if row['status'] != 'proved':
            print(f"{row['function']}: {row['status']} (see report.json)")
    print('PASS' if ok else 'FAIL')
    return int(not ok)


if __name__ == '__main__':
    sys.exit(main())
