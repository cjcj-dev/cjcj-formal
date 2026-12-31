#!/usr/bin/env python3
"""Standalone translation validator for the pure integer fragment of CR01 CHIR."""
import argparse
import json
import operator
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import z3 as z
from wire import Package

TRUE, FALSE = z.BoolVal(True), z.BoolVal(False)
BV64 = z.BitVecSort(64)
ARRAY = '@_CNat5ArrayIG_E<Int64>'
OPTION = '@_CNat6OptionIG_E<Int64>'
BRANCHES = ('Branch', 'MultiBranch')


def width(ty):
    m = re.fullmatch(r'U?Int(8|16|32|64)', ty)
    if not m:
        raise ValueError(f'unsupported integer type {ty}')
    return int(m[1])


def scalar(ty, val):
    return z.BoolVal(bool(val)) if ty == 'Bool' else z.BitVecVal(val, width(ty))


def resize(x, bits, signed):
    if bits == x.size():
        return x
    if bits < x.size():
        return z.Extract(bits-1, 0, x)
    return (z.SignExt if signed else z.ZeroExt)(bits-x.size(), x)


def any_of(xs):
    return z.simplify(z.Or(*list(xs)))


def both(*xs):
    return z.simplify(z.And(*xs))


@dataclass
class Slice:
    data: object
    start: object
    length: object


@dataclass
class SomeOrNone:
    none: object
    value: object


class Inputs:
    def __init__(self, signature, pre, post):
        self.fields = {}
        self.assume = []
        self.args = [self.make('arg'+str(k), ty, pre, post)
                     for k, ty in enumerate(signature[:-1])]
        self.domain = both(*self.assume)

    def variable(self, name, ty):
        if ty == 'Bool':
            x = z.Bool(name)
        elif ty == 'Memory':
            x = z.Array(name, BV64, BV64)
        else:
            x = z.BitVec(name, width(ty))
        self.fields[name] = (x, ty)
        return x

    def make(self, name, ty, pre, post):
        if ty == ARRAY:
            a = Slice(self.variable(name+'_data', 'Memory'),
                      self.variable(name+'_start', 'Int64'),
                      self.variable(name+'_length', 'Int64'))
            # All legal slices, including nonzero base offsets. No signed overflow.
            self.assume.extend([a.start >= 0, a.length >= 0, a.start + a.length >= 0])
            return a
        if ty == OPTION:
            for pkg in (pre, post):
                if pkg.enums[ty.split('<')[0]] != ('Some', 'None'):
                    raise ValueError('unrecognized Option layout')
            return SomeOrNone(self.variable(name+'_none', 'Bool'),
                              self.variable(name+'_value', 'Int64'))
        if ty in pre.enums:
            if pre.enums[ty] != post.enums[ty]:
                raise ValueError('different constructor order')
            tag = self.variable(name+'_tag', 'UInt32')
            self.assume.append(z.ULT(tag, len(pre.enums[ty])))
            return tag
        return self.variable(name, ty)

    def show(self, model):
        return {name: decode(model, value, ty) for name, (value, ty) in self.fields.items()}


def decode(model, value, ty):
    x = model.eval(value, model_completion=True)
    if z.is_bv_value(x):
        return x.as_signed_long() if ty.startswith('Int') else x.as_long()
    if z.is_bool(x):
        return z.is_true(x)
    return x.sexpr()


# Opcode tables are keyed by the *operand* signedness, never by a Bool result.
SIGNED = dict(LT=operator.lt, LE=operator.le, GT=operator.gt, GE=operator.ge)
UNSIGNED = dict(LT=z.ULT, LE=z.ULE, GT=z.UGT, GE=z.UGE)
SIMPLE = dict(Not=z.Not, BitNot=operator.invert, BitAnd=operator.and_,
              BitOr=operator.or_, BitXor=operator.xor, Equal=operator.eq,
              NotEqual=operator.ne, And=z.And, Or=z.Or)
ARITH = dict(Add=operator.add, Sub=operator.sub, Neg=operator.neg, Mul=operator.mul)


def arithmetic(ins, values, src):
    """Return (result, exceptional condition, reason). CR01 modes 1=wrap, 2=throw."""
    op = ins.op
    signed = src.startswith('Int')
    x = values[0]
    if op in SIMPLE:
        return SIMPLE[op](*values), FALSE, ''
    if op in SIGNED:
        return (SIGNED if signed else UNSIGNED)[op](*values), FALSE, ''
    if ins.mode not in (0, 1, 2):
        raise ValueError(f'unsupported overflow mode {ins}')
    n = x.size()
    never = ins.annotations.get(9, 0)
    if op == 'NumericCast':
        if ins.mode != 1:
            raise ValueError(f'unsupported cast {ins}')
        return resize(x, width(ins.ty), signed), FALSE, ''
    if op in ARITH:
        f = ARITH[op]
        result = f(*values)
        if ins.mode != 2 or never:
            return result, FALSE, ''
        # n+1 bits suffice for sums, differences and negation. Products need 2n.
        w = n*2 if op == 'Mul' else n+1
        wide = f(*(resize(v, w, signed) for v in values))
        return result, wide != resize(result, w, signed), 'overflow'
    if op not in ('Div', 'Mod', 'LShift', 'RShift'):
        raise ValueError(f'unsupported opcode {ins}')
    y = values[1]
    if op in ('Div', 'Mod'):
        special = both(x == 1 << (n-1), y == -1) if signed else FALSE
        if op == 'Mod':
            # MIN % -1 is zero even under throwing arithmetic.
            result = z.SRem(x, y) if signed else z.URem(x, y)
            bad = y == 0
        else:
            result = x / y if signed else z.UDiv(x, y)
            bad = z.Or(y == 0, special if ins.mode == 2 else FALSE)
        if never and (op == 'Div' or not signed):
            return result, z.Or(y == 0, special), 'unsafe division'
        return result, bad, 'division exception'
    count = resize(y, n, False)
    result = x << count if op == 'LShift' else (x >> count if signed else z.LShR(x, count))
    # Check the original count at its own width before truncation.
    return result, z.UGE(y, n), 'overshift'


class Execution:
    """Enumerate paths using local SSA environments and path-local stack slots.
    No guessed invariant. A feasible resource-limit frontier makes validation fail.
    """
    def __init__(self, package, function, inputs):
        self.pkg = package
        self.fn = function
        self.ends = []
        self.frontier = []
        self.events = defaultdict(list)
        self.walk(function, inputs.args, TRUE, ())
        self.coverage = any_of(pc for pc, _, _, _ in self.ends)
        self.unsafe = any_of(pc for pc, kind, _, _ in self.ends if kind.startswith('unsafe'))
        self.throws = any_of(pc for pc, kind, _, _ in self.ends if kind != 'return')
        self.result = scalar(function.signature[-1], 0)
        for pc, kind, v, _ in self.ends:
            if kind == 'return':
                self.result = z.If(pc, v, self.result)

    def fault(self, pc, bad, reason, ins):
        bad = z.simplify(bad)
        if z.is_false(bad):
            return pc
        self.ends.append((both(pc, bad), reason, None, ins.loc))
        return both(pc, z.Not(bad))

    def event(self, i, visit, edges):
        self.events[(i.eid, visit, i.op, i.loc)].append(edges)

    def call(self, ins, args, pc, visit, stack):
        s = ins.extra
        if s in ('@_CNatXRNat5ArrayIG_E4sizepgHv', '@_CNatXRNat5ArrayIlE4sizepgHv'):
            return args[0].length, pc
        if s in ('@_CNat5ArrayIG_EixHl', '@_CNat5ArrayIlEixHl'):
            a, index = args
            bad = z.UGE(index, a.length)
            self.event(ins, visit, [both(pc, bad), both(pc, z.Not(bad))])
            pc = self.fault(pc, bad, 'bounds', ins)
            return z.Select(a.data, a.start + index), pc
        f = self.pkg.function(s)
        if ins.ty == 'Nothing' and '.throw.' in s:
            # Verify the outlined block really terminates by raising.
            ops = f.blocks[f.entry]
            if ([i.op for i in ops] != ['Apply', 'Allocate', 'Apply', 'RaiseException']
                    or 'IndexOutOfBoundsException' not in ops[2].extra
                    or ops[-1].args != (ops[2].out,)):
                raise ValueError('unrecognized exception helper')
            return None, self.fault(pc, TRUE, 'bounds', ins)
        if s in stack or any(i.op in BRANCHES for i in f.instructions()):
            raise ValueError(f'unsupported recursive or branching call to {s}')
        return self.walk(f, args, pc, stack)

    def walk(self, fn, args, initial, stack):
        env = dict(zip(fn.params, args, strict=True))
        work = [(fn.entry, env, {}, initial, {})]
        while work:
            b, env, mem, pc, visits = work.pop()
            if z.is_false(pc):
                continue
            visit = visits.get(b, 0) + 1
            if visit > 16:
                self.frontier.append(pc)
                continue
            visits = {**visits, b: visit}
            for i in fn.blocks[b]:
                op, a = i.op, i.args
                if op == 'Debug':
                    continue
                if op == 'Goto':
                    work.append((a[0], env, mem, pc, visits))
                    break
                if op in BRANCHES:
                    test = env[a[0]]
                    if op == 'Branch':
                        preds = [test, z.Not(test)]
                    else:
                        cases = [test == k for k in i.extra]
                        if len(set(i.extra)) != len(cases):
                            raise ValueError('duplicate case')
                        preds = [z.Not(any_of(cases)), *cases]
                    edges = [both(pc, pred) for pred in preds]
                    self.event(i, visit, edges)
                    for target, edge in zip(a[1:], edges, strict=True):
                        work.append((target, env.copy(), mem.copy(), edge, visits))
                    break
                if op == 'Exit':
                    if fn.ret not in mem:
                        self.frontier.append(pc)
                        break
                    value = mem[fn.ret]
                    if stack:
                        return value, pc
                    self.ends.append((pc, 'return', value, i.loc))
                    break
                if op == 'Allocate':
                    mem.pop(i.out, None)
                    val = i.out
                elif op == 'Store':
                    mem[env[a[1]]] = env[a[0]]
                    continue
                elif op == 'Load':
                    if env[a[0]] not in mem:
                        self.frontier.append(pc)
                        break
                    val = mem[env[a[0]]]
                elif op == 'Constant':
                    val = scalar(i.ty, i.extra)
                elif op == 'Apply':
                    val, pc = self.call(i, [env[k] for k in a[1:]], pc, visit, stack+(fn.name,))
                elif op == 'Field':
                    obj = env[a[0]]
                    (idx,) = i.extra
                    if isinstance(obj, Slice):
                        val = (obj, obj.start, obj.length)[idx]
                    elif isinstance(obj, SomeOrNone):
                        val = (obj.none, obj.value)[idx]
                        if idx == 1:
                            pc = self.fault(pc, obj.none, 'unsafe option payload', i)
                    else:
                        raise ValueError(f'unsupported field {i}')
                elif op == 'StaticCast':
                    val = env[a[0]]
                    if not ((isinstance(val, SomeOrNone) and i.ty == 'Tuple<Bool,Int64>')
                            or (fn.types[a[0]] in self.pkg.enums and i.ty == 'UInt32')):
                        raise ValueError(f'unsupported static cast {i}')
                elif op == 'Intrinsic' and i.extra == 10:
                    obj, index = map(env.__getitem__, a)
                    # Unchecked accesses outside the slice are invalid, not valid throws.
                    bad = z.UGE(index - obj.start, obj.length)
                    pc = self.fault(pc, bad, 'unsafe unchecked read', i)
                    val = z.Select(obj.data, index)
                else:
                    val, bad, reason = arithmetic(i, [env[k] for k in a], fn.types[a[0]])
                    pc = self.fault(pc, bad, reason, i)
                if z.is_false(pc):
                    break
                env[i.out] = z.simplify(val) if z.is_expr(val) else val
            else:
                raise ValueError(f'unterminated block {b}')
        if stack:
            raise ValueError('callee did not return')

    def outcome(self, model):
        for pc, kind, v, loc in self.ends:
            if z.is_true(model.eval(pc, model_completion=True)):
                out = {'status': kind, 'location': loc}
                if kind == 'return':
                    out['value'] = decode(model, v, self.fn.signature[-1])
                return out
        raise ValueError('missing outcome')


def solve(domain, bad, path=None):
    """SAT is a witness. A timeout or UNKNOWN is never a proof."""
    solver = z.Solver()
    solver.set(timeout=30000)
    solver.add(domain, bad)
    result = solver.check()
    if result == z.unknown:
        raise RuntimeError(solver.reason_unknown())
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(solver.to_smt2() + ('(get-model)\n' if result == z.sat else ''))
    return solver.model() if result == z.sat else None


def partitions(execution):
    # Each vector contains one exact input set per outgoing edge at visit k.
    return {key: [any_of(edge) for edge in zip(*paths, strict=True)]
            for key, paths in execution.events.items()}


def branch_checks(inputs, pre, post):
    """Match edge domains in both directions, including case-chain/switch fusion.

    An edge may be the disjoint union of switch cases. For a constant decision
    the fold certificate is unsatisfiability of all alternative edge guards.
    """
    sides = [partitions(pre), partitions(post)]
    checks, bad = [], []
    cache = {}
    solver = z.Solver()
    solver.set(timeout=30000)
    solver.add(inputs.domain)

    def possible(expr):
        expr = z.simplify(expr)
        if z.is_false(expr):
            return False
        if expr not in cache:
            result = solver.check(expr)
            if result == z.unknown:
                raise RuntimeError(solver.reason_unknown())
            cache[expr] = result == z.sat
        return cache[expr]

    def match(edge, key, opposite, reach):
        # Prefer the same source position and visit. Only semantic equality
        # of the path predicates can certify an edge, never debug metadata.
        candidates = sorted(opposite, key=lambda k: (k[3] != key[3], k[1] != key[1]))
        for k in candidates:
            if k[3] != key[3] and ':0:0' not in (k[3], key[3]):
                continue
            if k[1] != key[1]:
                continue
            if 'MultiBranch' not in (k[2], key[2]) and possible(reach != any_of(opposite[k])):
                continue
            for j, other in enumerate(opposite[k]):
                if not possible(edge != other):
                    return [k[0], j], other
        for k in candidates:
            if k[2] == 'MultiBranch' and k[1] == key[1]:
                selected = [j for j, pred in enumerate(opposite[k]) if possible(both(edge, pred))]
                union = any_of(opposite[k][j] for j in selected)
                if not possible(edge != union):
                    return [k[0], selected], union
        return None, None

    for idx, side in enumerate(sides):
        for key, edges in side.items():
            eid, visit, op, loc = key
            live = [j for j, edge in enumerate(edges) if possible(edge)]
            record = dict(side=('pre', 'post')[idx], id=eid, visit=visit, op=op,
                          location=loc, reachable_edges=live, maps_to={})
            checks.append(record)
            for j, edge in enumerate(edges):
                if j not in live:
                    bad.append(edge)
                    continue
                target, other = match(edge, key, sides[1-idx], any_of(edges))
                if target is not None:
                    record['maps_to'][str(j)] = target
                    bad.append(edge != other)
                elif len(live) == 1:
                    record['folded'] = True
                    bad.append(edge != any_of(edges))
                else:
                    raise ValueError(f'unmatched reachable branch {key}, edge {j}')
    return checks, bad


def validate(p, q, symbol, target=None, output=None):
    f = p.function(symbol)
    g = q.function(symbol) if target is None else target
    if f.signature != g.signature:
        raise ValueError('signature change')
    inputs = Inputs(f.signature, p, q)
    a = Execution(p, f, inputs)
    b = Execution(q, g, inputs)
    # Verify total exploration separately. An uninitialised load on an
    # infeasible match default is harmless only if Z3 proves it unreachable.
    incomplete = z.Or(z.Not(a.coverage), z.Not(b.coverage), *a.frontier, *b.frontier)
    witness = solve(inputs.domain, z.Or(incomplete, a.unsafe))
    if witness is not None:
        raise ValueError(f'incomplete CFG or unsafe source for {symbol}: {inputs.show(witness)}')
    mismatch = z.Or(b.unsafe, a.throws != b.throws,
                    z.And(z.Not(a.throws), z.Not(b.throws), a.result != b.result))
    model = solve(inputs.domain, mismatch, output)
    detail = dict(symbol=symbol, signature=f.signature,
                  pre_instructions=len(list(f.instructions())),
                  post_instructions=len(list(g.instructions())),
                  never_overflow=[i.eid for i in g.instructions() if i.annotations.get(9)])
    if model is not None:
        # Prefer small reproducible slices for array witnesses.
        slices = [arg for arg in inputs.args if isinstance(arg, Slice)]
        for n in (0, 1, 3, 4) if slices else ():
            small = both(inputs.domain, *(both(arg.start == 0, arg.length == n) for arg in slices))
            candidate = solve(small, mismatch)
            if candidate is not None:
                model = candidate
                break
        return dict(detail, status='sat', inputs=inputs.show(model),
                    pre=a.outcome(model), post=b.outcome(model))
    checks, branch_bad = branch_checks(inputs, a, b)
    # One replayable refutation covers the whole proof, including each
    # branch certificate, reachability exclusions, and the unrolling frontier.
    aggregate = z.Or(incomplete, a.unsafe, mismatch, *branch_bad)
    if solve(inputs.domain, aggregate, output) is not None:
        raise ValueError(f'failed branch or completeness obligation for {symbol}')
    return dict(detail, status='unsat', branches=checks)


def symbols(package):
    prefix = f'@_CN{len(package.name)}{package.name}'
    for s in package.bodies:
        if s.startswith(prefix) and '.' not in s:
            m = re.match(r'(\d+)(.*)', s[len(prefix):])
            if m:
                name = m[2][:int(m[1])]
                if m[2][len(name):].startswith('H'):
                    yield name, s


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('pre', type=Path)
    cli.add_argument('post', type=Path)
    cli.add_argument('--function', action='append', help='source name or mangled symbol')
    cli.add_argument('--smt-dir', type=Path)
    ns = cli.parse_args()
    p, q = Package(ns.pre), Package(ns.post)
    results = []
    wanted = set(ns.function or [])
    found = set()
    for name, s in symbols(p):
        if wanted and not {name, s} & wanted:
            continue
        found.update((name, s))
        path = ns.smt_dir / (s+'.smt2') if ns.smt_dir else None
        results.append(validate(p, q, s, output=path))
    if not results or wanted - found:
        cli.error(f'no matching functions for {wanted - found}')
    print(json.dumps(results, indent=2))
    return int(any(r['status'] != 'unsat' for r in results))


if __name__ == '__main__':
    raise SystemExit(main())
