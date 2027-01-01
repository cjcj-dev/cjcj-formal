"""Replay the call-boundary contracts of individually pinned, bodyless declarations."""
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
import re
import sys

import z3 as z
from paired_smt import FORMAL, check_z3, source_root

sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
import symbol_coverage as sc

HERE = Path(__file__).resolve().parent
ABI = 'packages/codegen/src/ArenaCGCFunctionType.cj'
SEMA = 'packages/sema/src/TypeCheckCall.cj'
HANDLES = ('packages/codegen/src/LLVM.cj', 'packages/codegen/src/LLVMTargetMachine.cj')


@lru_cache(None)
def source(repo, path):
    return (source_root(repo) / path).read_text()


@lru_cache(None)
def handles():
    return {name for path in HANDLES for name in re.findall(
        r'\btype (LLVM\w+) = CPointer<', source('cjcj', path))}


def scalar(ty):
    if ty in ('CString', 'IntNative', 'UIntNative') or ty.startswith(('CPointer<', 'CFunc<')) or ty in handles():
        return 64
    if ty == 'Bool':
        return 1
    m = re.fullmatch(r'(?:U?Int|Float)(8|16|32|64)', ty)
    return int(m[1]) if m else None


@lru_cache(None)
def foreign_lines(repo, path):
    text = source(repo, path)
    words, offsets = sc.lex(text)
    pairs = sc.delimiters(words)
    lines = set()
    for i, word in enumerate(words):
        if word == 'foreign':
            end = pairs[i+1] if words[i+1] == '{' else i+2
            for j in range(i+1, end):
                if words[j] == 'func':
                    lines.add(text.count('\n', 0, offsets[j]) + 1)
    return lines


def signature(repo, path, row):
    # Split only top-level parameters. Nested tuples, callbacks and type arguments
    # must retain their commas. Skip varargs, defaults and unrecognized syntax.
    sig = row['signature'].partition(' where ')[0]
    m = re.fullmatch(r'(?:operator )?func [^(]+\((.*)\)\s*:\s*(.+)', sig)
    if not m or '...' in sig:
        return None
    params = []
    depth = start = 0
    for i, c in enumerate(m[1] + ',' if m[1] else ''):
        if c in '(<[':
            depth += 1
        elif c in ')]' or (c == '>' and m[1][i-1] != '-'):
            depth -= 1
        elif c == ',' and not depth:
            p = re.fullmatch(r'(\w+)(!?)\s*:\s*([^=]+)', m[1][start:i].strip())
            if not p:
                return None
            params.append((p[1], bool(p[2]), p[3].strip()))
            start = i + 1
    if depth or start != (len(m[1]) + 1 if m[1] else 0):
        return None
    result = m[2]
    if path == 'stdlib/libs/std/core/comparable.cj' and len(params) == 2 and result == 'Bool':
        ty = params[0][2]
        if ty == params[1][2] and scalar(ty) and row['name'].startswith(ty):
            return 'compare', params, row['name'][len(ty):]
    if (row['line'] in foreign_lines(repo, path) and all(not named and scalar(t) for _, named, t in params)
            and (scalar(result) or (params and result == 'Unit'))):
        return 'scalar', params, result
    if params and len(params) <= 10 and len(set(n for n, _, _ in params)) == len(params):
        return 'binding', params, result
    return None


def inventory(report):
    anchors = []
    for repo, data in report['repos'].items():
        key = sc.ALIASES[repo]
        for path, file in data['by_file'].items():
            for row in file['symbols']:
                if row['level'] >= 'L2' or row['has_body']:
                    continue
                parsed = signature(key, path, row)
                if not parsed:
                    continue
                name = row['qualified']
                line = row['line']
                model = f'{parsed[0]}:{key}:{path}:{line}:{name}'
                anchors.append(dict(repo=key, file=path, line=line, symbol=name,
                                    signature=row['signature'], model=model))
    return dict(anchors=anchors, compiler={p: sc.digest(source_root('cjcj') / p)
                                         for p in (ABI, SEMA, *HANDLES)})


def comparison(params, op):
    """Intrinsic predicate vs widened difference or IEEE sign/magnitude ordering."""
    ty = params[0][2]
    w = scalar(ty)
    a, b = z.BitVecs('a b', w)

    def predicate(lt, gt, eq):
        return {'Less': lt, 'Greater': gt, 'Equal': eq, 'NotEqual': z.Not(eq),
                'LessOrEqual': z.Or(lt, eq), 'GreaterOrEqual': z.Or(gt, eq)}[op]

    if ty.startswith('Float'):
        fmt = {16: z.Float16, 32: z.Float32, 64: z.Float64}[w]()
        x, y = z.fpBVToFP(a, fmt), z.fpBVToFP(b, fmt)
        impl = predicate(z.fpLT(x, y), z.fpGT(x, y), z.fpEQ(x, y))
        sign = 1 << (w-1)
        infinity = {16: 0x7c00, 32: 0x7f800000, 64: 0x7ff0000000000000}[w]
        ordered = z.And(z.ULE(a & (sign-1), infinity), z.ULE(b & (sign-1), infinity))
        zeros = z.And(a << 1 == 0, b << 1 == 0)
        ka, kb = [z.If(t < 0, ~t, t ^ sign) for t in (a, b)]
        spec = predicate(z.And(ordered, z.Not(zeros), z.ULT(ka, kb)),
                         z.And(ordered, z.Not(zeros), z.UGT(ka, kb)),
                         z.And(ordered, z.Or(zeros, a == b)))
        mutant = predicate(z.ULT(ka, kb), z.UGT(ka, kb), a == b)
    else:
        extend = z.ZeroExt if ty.startswith('U') else z.SignExt
        diff = extend(1, a) - extend(1, b)
        spec = predicate(diff < 0, diff > 0, diff == 0)
        impl = predicate(z.ULT(a, b), z.UGT(a, b), a == b) if ty.startswith('U') else predicate(a < b, a > b, a == b)
        # Narrow subtraction overflows; a truncated equality loses the sign bit.
        mutant = predicate(a-b < 0, a-b > 0, a << 1 == b << 1)
    return impl, impl != spec, mutant != spec


def scalar_call(params, result):
    """SysV AMD64 scalar subset: bit preservation, extension and spill order."""
    # AddParam uses two saturating counters. Read back independently by
    # ordinal in the class, with a common stack in *source* order for spills.
    code = source('cjcj', ABI)
    free = [int(re.search(rf'var {k}Regs = (\d+)', code)[1]) for k in ('integer', 'float')]
    frame = z.Array('frame', z.IntSort(), z.BitVecSort(64))
    slots = []
    spill = 0
    ranks = [0, 0]
    args = [t for _, _, t in params]
    types = args + ([] if result == 'Unit' else [result])
    for i, ty in enumerate(types):
        width = scalar(ty)
        value = z.BitVec(f'v{i}', width)
        fp = int(ty.startswith('Float'))
        if i == len(args):
            # Independent result channel; check the pre-call frame separately.
            write = read = 32 + fp
        else:
            if free[fp]:
                free[fp] -= 1
                write = (6, 14)[fp] - 1 - free[fp]
            else:
                write = 64 + spill
                spill += 1
            read = (0, 6)[fp] + ranks[fp]
            if ranks[fp] >= (6, 8)[fp]:
                read = 64 + max(0, ranks[0]-6) + max(0, ranks[1]-8)
            ranks[fp] += 1
        if width < 32:
            lane = (z.SignExt if ty.startswith('Int') else z.ZeroExt)(32-width, value)
        else:
            lane = value
        word = lane if lane.size() == 64 else z.Concat(z.BitVec(f'pad{i}', 64-lane.size()), lane)
        frame = z.Store(frame, write, word)
        slots.append((read, ty, value, write))

    def corrupt(image):
        # A late argument overwrites the preceding live lane. With fewer than
        # two arguments, lose the top payload bit (e.g. pointer truncation).
        if len(args) > 1:
            return z.Store(image, slots[len(args)-2][3], image[slots[len(args)-1][3]])
        last = slots[0][3]
        mask = (1 << (slots[0][2].size() - 1)) - 1
        return z.Store(image, last, image[last] & mask)

    def violates(image):
        bad = []
        for read, ty, original, _ in slots:
            word = image[read]
            w = original.size()
            bad.append(z.Extract(w-1, 0, word) != original)
            if w < 32:
                negative = z.And(ty in ('Int8', 'Int16'), original < 0)
                bad.append(z.Extract(31, w, word) != z.If(negative, z.BitVecVal(-1, 32-w), z.BitVecVal(0, 32-w)))
        return z.Or(*bad)

    live = z.And(*[image_value != 0 for _, _, image_value, _ in slots])
    return z.And(live, z.Not(violates(frame))), violates(frame), violates(corrupt(frame))


def binding(params, _result):
    """CheckArgsWithParamName + exact type check after instantiation, fixed arity."""
    n = len(params)
    # Label 0 is positional, 1..n denote formal names, n+1 is a fresh name.
    labels = [z.Int(f'label{i}') for i in range(n)]
    actual = [z.Int(f'type{i}') for i in range(n)]
    tags = {t: i for i, (_, _, t) in enumerate(params)}
    marks = [z.BoolVal(False)] * n
    seen_named = z.BoolVal(False)
    guards = []
    type_checks = []
    for i, label in enumerate(labels):
        hit = [label == j+1 if named else z.And(label == 0, i == j)
               for j, (_, named, _) in enumerate(params)]
        guards.append(z.And(z.Or(*hit), z.Not(z.And(seen_named, label == 0))))
        for j, (_, _, ty) in enumerate(params):
            guards.append(z.Not(z.And(hit[j], marks[j])))
            type_checks.append(z.Implies(hit[j], actual[i] == tags[ty]))
            marks[j] = z.Or(marks[j], hit[j])
        seen_named = z.Or(seen_named, label != 0)
    # Relational spec, from the formal side: every required slot receives
    # exactly one correctly typed actual, independent of named-argument order.
    required = []
    for j, (_, named, ty) in enumerate(params):
        if named:
            required.append(z.Or(*[z.And(labels[i] == j+1, actual[i] == tags[ty]) for i in range(n)]))
        else:
            required.append(z.And(labels[j] == 0, actual[j] == tags[ty]))
    legal = z.And(*required)
    mapped = z.And(*(guards + marks))
    accepted = z.And(mapped, *type_checks)
    # Dropping type checking for the last actual must admit a bad call.
    loose = z.And(mapped, *type_checks[:-n])
    return accepted, accepted != legal, loose != legal


def run(data):
    for path, digest in data['compiler'].items():
        if sc.digest(source_root('cjcj') / path) != digest:
            raise ValueError(f'review compiler change: {path}')
    solver = z.Solver()
    solver.set(timeout=5000)
    seen = set()
    counts = Counter()
    previous = None
    for anchor in data['anchors']:
        key = anchor['repo'], anchor['file']
        if key != previous:
            rows = sc.extract_symbols(source(*key))
            previous = key
        model = anchor['model']
        match, _ = sc.resolve(rows, anchor['symbol'], {anchor['line']})
        if (len(match) != 1 or match[0]['has_body'] or match[0]['signature'] != anchor['signature']
                or model in seen):
            raise ValueError(f'declaration drift: {model}')
        seen.add(model)
        family, params, result = signature(*key, match[0])
        if model != f"{family}:{key[0]}:{key[1]}:{anchor['line']}:{match[0]['qualified']}":
            raise ValueError(model)
        counts[key[0], family] += 1
        proof = {'scalar': scalar_call, 'binding': binding, 'compare': comparison}[family]
        reachable, bad, mutant = proof(params, result)
        for side, query, expected in [('live', reachable, z.sat), ('fixed', bad, z.unsat), ('neg', mutant, z.sat)]:
            solver.push()
            solver.add(query)
            got = check_z3(solver)
            if got != expected:
                raise AssertionError((model, side, got, solver.model() if got == z.sat else ''))
            if side != 'live':
                witness = str(solver.model()).replace('\n', '') if got == z.sat else ''
                print(f'[PASS] {model}/{side}: z3 {str(got).upper()} {witness}')
            solver.pop()
    print(f'PASS: {len(seen)} proof pairs: {counts}')


if __name__ == '__main__':
    manifest = HERE / 'anchors.json'
    if len(sys.argv) == 3 and sys.argv[1] == '--inventory':
        manifest.write_text(json.dumps(inventory(json.loads(Path(sys.argv[2]).read_text())), indent=1) + '\n')
    else:
        run(json.loads(manifest.read_text()))
