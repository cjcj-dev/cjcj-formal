"""Translation validation for acyclic, first-order integer cjcj functions.

The two interpreters share only the input relation, bit-vector primitives and
the trace format. CHIR determines the specification. No Cangjie source, LLVM
operand names, corpus names or test vectors are used to compute its results.
"""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import operator
from pathlib import Path
import re

import z3 as z


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def parse(pattern, line):
    match = re.fullmatch(pattern, line)
    require(match, f"unsupported syntax: {line}")
    return match.groups()


def parts(s):
    """Commas at top level only, including quoted LLVM tuple names."""
    depth = start = 0
    quoted = False
    result = []
    for i, c in enumerate(s):
        if c == '"':
            quoted = not quoted
        elif not quoted:
            depth += (c in '<([{') - (c in '>)]}')
            if c == ',' and depth == 0:
                result.append(s[start:i].strip())
                start = i + 1
    require(not depth and not quoted, s)
    return result + ([s[start:].strip()] if s.strip() else [])


def width(t):
    if t == 'Bool':
        return 1
    w, = parse(r'U?Int(8|16|32|64)', t)
    return int(w)


def bit(p):
    return z.If(p, z.BitVecVal(1, 1), z.BitVecVal(0, 1))


def literal(s, w):
    return z.BitVecVal({'true': '1', 'false': '0', 'null': '0'}.get(s, s), w)


def resize(x, w, signed):
    if w < x.size():
        return z.Extract(w - 1, 0, x)
    return (z.SignExt if signed else z.ZeroExt)(w - x.size(), x)


def align(n, a):
    return (n + a - 1) // a * a


@dataclass(frozen=True)
class Layout:
    size: int
    align: int
    fields: tuple = ()  # (offset, child layout)
    bits: int = 0

    def at(self, indexes):
        offset, node = 0, self
        for i in indexes:
            require(0 <= i < len(node.fields), (self, indexes))
            delta, node = node.fields[i]
            offset += delta
        return offset, node

    def describe(self):
        return dict(bytes=self.size, alignment=self.align, bits=self.bits,
                    fields=[dict(offset=k, **v.describe()) for k, v in self.fields])


def scalar(w):
    n = (w + 7) // 8
    return Layout(n, n, bits=w)


def record(fields, packed=False):
    pos, alignment, slots = 0, 1, []
    for f in fields:
        a = 1 if packed else f.align
        pos = align(pos, a)
        slots.append((pos, f))
        alignment = max(alignment, a)
        pos += f.size
    return Layout(align(pos, alignment), alignment, tuple(slots))


OPTION = '@_CNat6OptionIG_E'
PTR = 'ptr addrspace(1)'


class Chir:
    def __init__(self, text):
        self.package = re.search(r'^package: (\w+)$', text, re.M)[1]
        prefix = f'@_CN{len(self.package)}{self.package}'
        self.structs, self.enums, self.functions = {}, {}, {}
        for kind, t, body in re.findall(r'^(struct|enum) (@\S+)\n((?:  .+\n)*)', text, re.M):
            if not t.startswith(prefix) and t != OPTION:
                continue
            if kind == 'struct':
                self.structs[t] = re.findall(r'field \w+: (.+)', body)
            else:
                self.enums[t] = re.findall(r'case (\w+): \((.*?)\) ->', body)
        if OPTION in self.enums:
            require([n for n, _ in self.enums[OPTION]] == ['Some', 'None'], 'Option ordering')
        for sym, args, result, body in re.findall(
                r'^func (@\S+): \(([^\n]*)\) -> (\S+) \{\n(.*?)^\}', text, re.M | re.S):
            if not sym.startswith(prefix):
                continue
            n, suffix = parse(r'(\d+)(.*)', sym[len(prefix):])
            name = suffix[:int(n)] + ('.init' if '<init>' in sym else '')
            require(name not in self.functions, 'overload unsupported: ' + name)
            self.functions[name] = (sym, parts(args), result, body)
        require(self.functions, 'no local CHIR functions')

    def typename(self, t):
        if t.startswith('Tuple<'):
            return '%"' + t.replace(' ', '') + '"'
        if t.startswith(OPTION + '<'):
            return '%enum.OptionLike.Ref' if niche(t) else '%"enum.std.core:Option' + t[len(OPTION):] + '"'
        short = re.search(r'(\D\w*)E$', t.split(self.package, 1)[1])[1]
        kind = 'record' if t in self.structs else 'enum'
        return f'%"{kind}.{self.package}:{short}"'

    def layout(self, t):
        if t.startswith('Tuple<'):
            return record(self.layout(x) for x in parts(t[6:-1]))
        if t in self.structs:
            return record(self.layout(x) for x in self.structs[t])
        if t.startswith(OPTION + '<'):
            require(OPTION in self.enums, 'missing Option')
            if niche(t):
                return record([scalar(64), Layout(0, 1)])
            return record([scalar(1), self.layout(t[len(OPTION)+1:-1])])
        if t in self.enums:
            # Exhaustive non-reference associated enums use a packed byte
            # union on this target, not the naturally aligned ObjLayout.
            payload = max(sum(self.layout(x).size for x in parts(p)) for _, p in self.enums[t])
            return record([Layout(4 + payload, 1)]) if payload else scalar(32)
        return scalar(width(t))


def niche(t):
    return t.startswith(OPTION + '<Ref<')


class LLVM:
    def __init__(self, text):
        require('target datalayout = "e-m:e-i64:64-i128:128-f80:128-n8:16:32:64-S128"' in text
                and 'target triple = "x86_64-unknown-linux-gnu"' in text, 'unsupported target')
        self.ranges = {ref: (int(w), int(lo), int(hi)) for ref, w, lo, hi in re.findall(
            r'^!(\d+) = !\{i(\d+) (-?\d+), i\2 (-?\d+)\}', text, re.M)}
        self.types = dict(re.findall(r'^(%\S+) = type (.+)$', text, re.M))
        self.functions = {}
        for result, symbol, params, body in re.findall(
                r'^define (?:noundef )?(i\d+|void) @"?(_CN[^" (]+)"?\(([^\n]*)\) #[^\n]*\{\n(.*?)^\}',
                text, re.M | re.S):
            self.functions['@' + symbol] = (result, parts(params), body)
        # Match the cold arithmetic exception helper to its constant String.
        self.messages = {}
        data = re.findall(r'^@"\$const_cjstring_data\..*? c"(.*)"', text, re.M)
        if len(data) == 1:
            buf = re.sub(r'\\([0-9A-Fa-f]{2})', lambda m: chr(int(m[1], 16)), data[0])
            for key, start, size in re.findall(
                    r'^@"(\$const_cjstring\.[^"]+)" = .*?null, i32 (\d+), i32 (\d+) \}', text, re.M):
                self.messages[key] = buf[int(start):int(start)+int(size)]

    def layout(self, ty):
        if ty == PTR:
            return scalar(64)
        if ty.startswith('i'):
            return scalar(int(ty[1:]))
        if ty.startswith('['):
            length, = parse(r'\[(\d+) x i8\]', ty)
            return Layout(int(length), 1)
        raw = self.types[ty]
        packed = raw.startswith('<')
        fields, = parse(r'\{(.*)\}', raw.strip('<>'))
        return record([self.layout(t) for t in parts(fields)], packed)


@dataclass(frozen=True)
class Pointer:
    arg: int
    offset: int = 0


class Inputs:
    """Each aggregate is an independent little-endian byte image, padding included."""
    def __init__(self, chir, ll, types, params):
        self.variables, self.domain, self.layouts = {}, [], {}
        self.cargs, self.largs, self.images, self.bases = [], {}, {}, {}
        if types and types[0].startswith('Ref<'):
            require(params[1] == PTR + ' %"$BP"' and params[-1] == 'ptr %outerTI', params)
            params = [params[0]] + params[2:-1]
        require(len(types) == len(params), (types, params))
        for i, (t, p) in enumerate(zip(types, params)):
            ty, name = parse(r'(ptr addrspace\(1\)|ptr|i\d+)(?: [^%]+)? (%[\w.]+)', p)
            key = f'arg{i}'
            receiver = t.startswith('Ref<')
            if receiver:
                t = t[4:-1]
            layout = chir.layout(t)
            if not layout.bits:
                llname = chir.typename(t)
                actual = ll.layout(llname)
                self.layouts[t] = dict(llvm=llname, **layout.describe())
                require(layout == actual, f'ABI mismatch {t}: {layout} != {actual}')
            if niche(t):
                require(ty == PTR, p)
                tag = self.var(key + '.none', 1)
                payload = self.var(key + '.nonnull', 64)
                self.domain.append(payload != 0)
                src, dst = (tag, payload), z.If(tag == 1, z.BitVecVal(0, 64), payload)
            elif layout.bits:
                require(ty == 'i' + str(layout.bits), p)
                src = dst = self.var(key, layout.bits)
            else:
                require(ty == (PTR if receiver else 'ptr'), p)
                raw = self.var(key + '.image', layout.size * 8)
                base = self.var(key + '.address', 64)
                self.domain.extend([base != 0, base & (layout.align-1) == 0,
                                    z.ULE(base, (1 << 64)-1-layout.size)])
                self.images[i], self.bases[i] = raw, base
                src = dst = Pointer(i)
                if t.startswith(OPTION + '<'):
                    self.domain.append(z.ULE(z.Extract(7, 0, raw), 1))
            if t in chir.enums:
                tag = src if layout.bits else self.read(src, 32)
                self.domain.append(z.ULT(tag, len(chir.enums[t])))
            self.cargs.append(src)
            self.largs[name] = dst

    def var(self, name, w):
        self.variables[name] = x = z.BitVec(name, w)
        return x

    def read(self, ptr, w):
        lo = 8 * ptr.offset
        return z.Extract(lo + w - 1, lo, self.images[ptr.arg])


@dataclass
class End:
    pc: object
    kind: str
    value: object
    accesses: list
    path: tuple
    message: str = ''


class Trace:
    def __init__(self):
        self.edges = defaultdict(list)
        self.ends, self.errors = [], []
        self.seen = set()

    def edge(self, start, arm, dest, pc):
        self.edges[f'{start} {arm} -> {dest}'].append(pc)
        return pc

    def guard(self, start, yes, no, pc, test):
        return (self.edge(start, 'true', yes, z.And(pc, test)),
                self.edge(start, 'false', no, z.And(pc, z.Not(test))))

    def fail_if(self, pc, test, why):
        self.errors.append((z.And(pc, test), why))

    def dispatch(self, start, pc, x, cases, default):
        other = pc
        for k, dest in cases:
            pred = x == k
            arm = 'case ' + str(k % (1 << x.size()))
            yield dest, self.edge(start, arm, dest, z.And(pc, pred))
            other = z.And(other, z.Not(pred))
        yield default, self.edge(start, 'default', default, other)


def cfg(body, llvm):
    blocks = {}
    pending = ''
    for raw in body.splitlines():
        line = re.split(r';|, !', raw)[0].strip() if llvm else raw.strip()
        if llvm and '!range ' in raw:
            line += ' range ' + re.search(r'!range !(\d+)', raw)[1]
        if not line or line.startswith('group '):
            continue
        if line.endswith(':'):
            label = line[:-1].replace('block #', 'bb')
            require(label not in blocks, label)
            blocks[label] = current = []
        elif line.startswith('switch ') or pending:
            pending += ' ' + line
            if line.endswith(']'):
                current.append(pending.strip())
                pending = ''
        else:
            current.append(line)
    require(not pending and all(blocks.values()), 'incomplete CFG')
    return blocks


def arithmetic(op, x, y):
    return {'add': operator.add, 'sub': operator.sub, 'mul': operator.mul}[op](x, y)


def overflow(op, x, y, signed):
    w = x.size()
    # Use an exact double-width intermediate and a representability test.
    full = arithmetic(op, resize(x, 2*w, signed), resize(y, 2*w, signed))
    return full != resize(z.Extract(w-1, 0, full), 2*w, signed)


def chir_execution(module, fn, inputs, mode):
    _, types, result, body = fn
    args, start = re.search(r'group 0\((.*?)\) entry #(\d+)', body).groups()
    ids = parts(args)
    blocks = cfg(body, False)
    trace = Trace()
    entry = 'bb' + start
    if result != 'Void':
        trace.edge('allocas', 'goto', entry, z.BoolVal(True))
    vartypes = dict(zip(ids, types))
    vartypes.update(re.findall(r'^    (%\d+): (.*?) = ', body, re.M))
    ret = re.search(r'(%\d+): Ref<.*?> = Allocate<', body)
    ret = ret[1] if ret else None
    signed_ops = {'LT': operator.lt, 'GT': operator.gt, 'LE': operator.le, 'GE': operator.ge}
    unsigned_ops = {'LT': z.ULT, 'GT': z.UGT, 'LE': z.ULE, 'GE': z.UGE}
    stack = [(entry, z.BoolVal(True), dict(zip(ids, inputs.cargs)), {}, [], ())]
    while stack:
        label, pc, env, mem, accesses, path = stack.pop()
        require(label not in path, 'CHIR loop')
        path += (label,)
        trace.seen.add(label)
        site = label

        def trap(guard, target, kind, message=''):
            trace.ends.append(End(guard, kind, None, accesses.copy(), path + (target,), message))

        def push(dest, cond):
            stack.append((dest, cond, env.copy(), mem.copy(), accesses.copy(), path))

        def read(ptr, w):
            x = inputs.read(ptr, w)
            accesses.append(('read', ptr, x))
            return x

        for line in blocks[label][:-1]:
            out, ty, op, rest = parse(r'(%\d+): (.*?) = (\S+)(?: (.*))?', line)
            operands = parts(rest or '')
            if op == 'Debug' or op.startswith('Allocate<') or (op == 'Constant' and ty == 'Unit'):
                continue
            if op == 'Store':
                mem[operands[1]] = env[operands[0]]
                continue
            if op == 'Load':
                if rest not in mem:
                    trace.fail_if(pc, True, 'CHIR uninitialized load')
                env[out] = mem.get(rest, literal('0', width(ty)))
                continue
            if op == 'Constant':
                env[out] = literal(rest, width(ty))
                continue
            a = env[operands[0]]
            at = vartypes[operands[0]]
            signed = at.startswith('Int')
            if op.startswith('StoreElementRef['):
                dest = env[operands[1]]
                obj = module.layout(vartypes[operands[1]][4:-1])
                offset, child = obj.at([int(op[16:-1])])
                require(child == module.layout(at), line)
                if isinstance(a, Pointer):
                    for k, f in child.fields:
                        x = read(Pointer(a.arg, k), f.bits)
                        accesses.append(('write', Pointer(dest.arg, offset + k), x))
                else:
                    accesses.append(('write', Pointer(dest.arg, offset), a))
                continue
            if op == 'ClassStaticCast':
                value = a  # enum -> tag or variant view, representation unchanged
            elif op.startswith('Field['):
                idx = list(map(int, re.findall(r'\[(\d+)\]', op)))
                if isinstance(a, tuple):
                    value = a[idx[0]]
                else:
                    root = types[a.arg]
                    if root in module.enums:
                        if idx == [0]:
                            require(ty == 'UInt32', line)
                            offset = 0
                        else:
                            require(idx == [1], line)
                            cases = module.enums[root]
                            valid = [inputs.read(a, 32) == k for k, (_, t) in enumerate(cases) if t == ty]
                            trace.fail_if(pc, z.Not(z.Or(*valid)), 'wrong CHIR variant')
                            offset = 4
                    else:
                        offset, leaf = module.layout(root).at(idx)
                        require(leaf == scalar(width(ty)), line)
                        if root.startswith(OPTION + '<') and idx == [1]:
                            trace.fail_if(pc, inputs.read(a, 1) != 0, 'None payload')
                    value = read(Pointer(a.arg, offset), width(ty))
            elif op == 'NumericCast':
                w = width(ty)
                if mode == 'throwing':
                    require(signed and ty.startswith('Int') and w < a.size(), line)
                    pc, low = trace.guard(site, 'lower.bound.ok', 'lower.bound.overflow',
                                          pc, a >= -(1 << (w-1)))
                    pc, high = trace.guard('lower.bound.ok', 'upper.bound.ok', 'upper.bound.overflow',
                                           pc, a < (1 << (w-1)))
                    trap(low, 'lower.bound.overflow', 'Overflow')
                    trap(high, 'upper.bound.overflow', 'Overflow')
                    site = 'overflow.throwing.end'
                    trace.edge('upper.bound.ok', 'goto', site, pc)
                value = resize(a, w, signed)
            else:
                b = env[operands[1]]
                if op in signed_ops:
                    value = bit((signed_ops if signed else unsigned_ops)[op](a, b))
                elif op in ('Equal', 'NotEqual'):
                    value = bit(a == b if op == 'Equal' else a != b)
                elif op in ('BitAnd', 'BitOr', 'BitXor'):
                    value = {'BitAnd': operator.and_, 'BitOr': operator.or_, 'BitXor': operator.xor}[op](a, b)
                elif op in ('Add', 'Sub', 'Mul'):
                    value = arithmetic(op.lower(), a, b)
                    if mode == 'throwing':
                        ov = overflow(op.lower(), a, b, signed)
                        bad, pc = trace.guard(site, 'overflow', 'normal', pc, ov)
                        trap(bad, 'overflow', 'Overflow')
                        site = 'normal'
                elif op == 'Div':
                    require(mode == 'wrapping', line)
                    if signed:
                        minimum = -(1 << (a.size()-1))
                        special = z.And(a == minimum, b == -1)
                        wrap, normal = trace.guard(site, 'overflow', 'normal', pc, special)
                        zero, ok = trace.guard('normal', 'divisorIs0', 'divisorIsNot0', normal, b == 0)
                        trace.edge('overflow', 'goto', 'end', wrap)
                        trace.edge('divisorIsNot0', 'goto', 'end', ok)
                        pc, site = z.Or(wrap, ok), 'end'
                        value = z.If(special, a, a / b)
                    else:
                        zero, pc = trace.guard(site, 'divisorIs0', 'divisorIsNot0', pc, b == 0)
                        site, value = 'divisorIsNot0', z.UDiv(a, b)
                    trap(zero, 'divisorIs0', 'Arithmetic', 'zero')
                elif op in ('LShift', 'RShift'):
                    count_signed = vartypes[operands[1]].startswith('Int')
                    # Both overshift edges throw ArithmeticException. Separately
                    # check the human-readable reason against the CHIR count type.
                    bad, pc = trace.guard(site, 'shift.overshift', 'shift.ok', pc, z.UGE(b, a.size()))
                    negative = b < 0 if count_signed else z.BoolVal(False)
                    neg, large = trace.guard('shift.overshift', 'shift.negative', 'shift.too.large', bad, negative)
                    trap(neg, 'shift.negative', 'Arithmetic', 'negative')
                    trap(large, 'shift.too.large', 'Arithmetic', 'large')
                    site = 'shift.ok'
                    n = resize(b, a.size(), False)
                    value = a << n if op == 'LShift' else (a >> n if signed else z.LShR(a, n))
                else:
                    raise ValueError(line)
            if z.is_bv(value):
                require(value.size() == width(ty), line)
            env[out] = value

        term = blocks[label][-1]
        if term == 'Exit':
            if result != 'Void' and ret not in mem:
                trace.fail_if(pc, True, 'uninitialized CHIR return')
            trace.ends.append(End(pc, 'return', mem.get(ret), accesses, path))
        elif term.startswith('GoTo'):
            dest = 'bb' + parse(r'GoTo -> #(\d+)', term)[0]
            push(dest, trace.edge(site, 'goto', dest, pc))
        elif term.startswith('Branch'):
            x, yes, no = parse(r'Branch (%\d+) -> #(\d+), #(\d+)', term)
            t, f = trace.guard(site, 'bb'+yes, 'bb'+no, pc, env[x] == 1)
            push('bb'+yes, t)
            push('bb'+no, f)
        else:
            x, default, arms = parse(r'MultiBranch (%\d+) -> #(\d+), (.+)', term)
            cases = [(int(k), 'bb'+d) for k, d in (parse(r'(-?\d+): #(\d+)', s) for s in parts(arms))]
            for d, p in trace.dispatch(site, pc, env[x], cases, 'bb'+default):
                push(d, p)
    require(trace.seen == blocks.keys(), 'disconnected CHIR block')
    return trace


PREDICATES = dict(eq=operator.eq, ne=operator.ne, slt=operator.lt, sle=operator.le,
                  sgt=operator.gt, sge=operator.ge, ult=z.ULT, ule=z.ULE, ugt=z.UGT, uge=z.UGE)
BINARY = dict(add=operator.add, sub=operator.sub, mul=operator.mul, shl=operator.lshift,
              lshr=z.LShR, ashr=operator.rshift, sdiv=operator.truediv, udiv=z.UDiv,
              **{'and': operator.and_, 'or': operator.or_, 'xor': operator.xor})


def llvm_execution(module, fn, inputs):
    result, _, body = fn
    blocks = cfg(body, True)
    trace = Trace()
    stack = [(next(iter(blocks)), z.BoolVal(True), inputs.largs.copy(), {}, [], ())]

    while stack:
        label, pc, env, mem, accesses, path = stack.pop()
        require(label not in path, 'LLVM loop')
        prev = path[-1] if path else None
        path += (label,)
        trace.seen.add(label)
        exception = None

        def push(dest, cond):
            stack.append((dest, cond, env.copy(), mem.copy(), accesses.copy(), path))

        def get(s, w):
            w = int(w)
            if s in ('undef', 'poison'):
                trace.fail_if(pc, True, s + ' at ' + label)
                return literal('0', w)
            x = env[s] if s.startswith('%') else literal(s, w)
            require(z.is_bv(x) and x.size() == w, (label, s, w))
            return x

        for line in blocks[label][:-1]:
            out, inst = line.split(' = ', 1) if ' = ' in line else (None, line)
            op = inst.split()[0]
            if op == 'alloca':
                w, al = parse(r'alloca i(\d+), align (\d+)', inst)
                mem[out] = (int(w), int(al), None)
                continue
            if op == 'getelementptr':
                ty, base, *idx = parts(re.sub(r'^getelementptr (?:inbounds )?(?:nuw )?', '', inst))
                p = env[parse(r'ptr(?: addrspace\(1\))? (%\S+)', base)[0]]
                ix = [int(parse(r'i(?:32|64) (-?\d+)', s)[0]) for s in idx]
                layout = module.layout(ty)
                delta = ix[0]*layout.size + layout.at(ix[1:])[0]
                ptr = Pointer(p.arg, p.offset + delta)
                trace.fail_if(pc, not (0 <= ptr.offset <= inputs.images[p.arg].size()//8), 'out-of-bounds GEP')
                env[out] = ptr
                continue
            if op in ('load', 'store'):
                inst, _, range_ref = inst.partition(' range ')
                w, val, ptr, al = parse(r'(?:load|store) i(\d+)(?: (\S+?))?, ptr(?: addrspace\(1\))? (%\S+), align (\d+)', inst)
                w, al = int(w), int(al)
                if ptr in mem:
                    bits, guaranteed, stored = mem[ptr]
                    require(w == bits, line)
                    trace.fail_if(pc, al > guaranteed, 'overaligned stack access')
                    if op == 'store':
                        mem[ptr] = (bits, guaranteed, get(val, w))
                    else:
                        if stored is None:
                            trace.fail_if(pc, True, 'uninitialized stack load')
                        env[out] = stored if stored is not None else literal('0', w)
                else:
                    p = env[ptr]
                    address = inputs.bases[p.arg] + p.offset
                    trace.fail_if(pc, address & (al-1) != 0, 'misaligned ' + inst)
                    if p.offset < 0 or p.offset*8+w > inputs.images[p.arg].size():
                        trace.fail_if(pc, True, 'out-of-bounds ' + inst)
                        if op == 'load':
                            env[out] = literal('0', w)
                    elif op == 'load':
                        env[out] = inputs.read(p, w)
                        accesses.append(('read', p, env[out]))
                    else:
                        accesses.append(('write', p, get(val, w)))
                if range_ref:
                    bits, lo, hi = module.ranges[range_ref]
                    require(op == 'load' and bits == w and 0 <= lo < hi < (1 << w), line)
                    trace.fail_if(pc, z.Or(z.ULT(env[out], lo), z.UGE(env[out], hi)), 'load !range violation')
                continue
            if op == 'icmp':
                pred, ty, x, y = parse(r'icmp (\w+) (i\d+|ptr addrspace\(1\)) (\S+), (\S+)', inst)
                w = 64 if ty == PTR else int(ty[1:])
                value = bit(PREDICATES[pred](get(x, w), get(y, w)))
            elif op in ('trunc', 'zext', 'sext'):
                w, x, target = parse(r'\w+ i(\d+) (\S+) to i(\d+)', inst)
                require(int(w) > int(target) if op == 'trunc' else int(w) < int(target), line)
                value = resize(get(x, w), int(target), op == 'sext')
            elif op in BINARY:
                flags, w, x, y = parse(r'\w+ ((?:(?:nsw|nuw) )*)i(\d+) (\S+), (\S+)', inst)
                a, b = get(x, w), get(y, w)
                if op in ('sdiv', 'udiv'):
                    trace.fail_if(pc, b == 0, 'LLVM division by zero')
                    if op == 'sdiv':
                        trace.fail_if(pc, z.And(a == -(1 << (int(w)-1)), b == -1), 'sdiv overflow')
                if op in ('shl', 'ashr', 'lshr'):
                    trace.fail_if(pc, z.UGE(b, int(w)), 'LLVM overshift poison')
                for flag in flags.split():
                    require(op in ('add', 'mul', 'sub'), line)
                    trace.fail_if(pc, overflow(op, a, b, flag == 'nsw'), flag + ' poison')
                value = BINARY[op](a, b)
            elif op == 'phi':
                w, incoming = parse(r'phi i(\d+) (.+)', inst)
                values = dict((pred, x) for x, pred in
                              (parse(r'\[ (\S+), %(\S+) \]', s) for s in parts(incoming)))
                value = get(values[prev], w)
            elif op == 'extractvalue':
                w, pair, k = parse(r'extractvalue \{ i(\d+), i1 \} (%\S+), ([01])', inst)
                require(env[pair][0].size() == int(w), line)
                value = env[pair][int(k)]
            elif inst.startswith('call i1 @llvm.expect.'):
                x, = parse(r'call i1 @llvm.expect.i1\(i1 (\S+), i1 (?:false|true)\)', inst)
                value = get(x, 1)
            elif inst.startswith('call {'):
                w, sign, kind, x, y = parse(
                    r'call \{ i(\d+), i1 \} @llvm\.([su])(add|sub|mul)\.with\.overflow\.i\1\(i\1 (\S+), i\1 (\S+)\)', inst)
                a, b = get(x, w), get(y, w)
                # Model the LLVM flag via Z3's dedicated overflow primitives.
                signed = sign == 's'
                if kind == 'add':
                    safe = z.And(z.BVAddNoOverflow(a, b, signed), z.BVAddNoUnderflow(a, b) if signed else True)
                elif kind == 'sub':
                    safe = z.And(z.BVSubNoUnderflow(a, b, signed), z.BVSubNoOverflow(a, b) if signed else True)
                else:
                    safe = z.And(z.BVMulNoOverflow(a, b, signed), z.BVMulNoUnderflow(a, b) if signed else True)
                value = (BINARY[kind](a, b), bit(z.Not(safe)))
            elif inst.startswith('call void'):
                kind, key = parse(r'call void @"rt\$Create(Arithmetic|Overflow)Exception_msg\.cold\.([^"]+)"\(\)', inst)
                require(exception is None, line)
                exception = (kind, module.messages[key])
                continue
            else:
                raise ValueError(line)
            require(out, line)
            env[out] = value

        term = blocks[label][-1]
        require(exception is None or term == 'unreachable', term)
        if term == 'unreachable':
            if exception is None:
                trace.fail_if(pc, True, 'reachable LLVM unreachable')
                exception = ('UB', '')
            trace.ends.append(End(pc, exception[0], None, accesses, path, exception[1]))
        elif term.startswith('ret '):
            ty, x = parse(r'ret (i\d+|void)(?: (\S+))?', term)
            require(ty == result, term)
            trace.ends.append(End(pc, 'return', None if ty == 'void' else get(x, ty[1:]), accesses, path))
        elif term.startswith('br label'):
            d, = parse(r'br label %(\S+)', term)
            push(d, trace.edge(label, 'goto', d, pc))
        elif term.startswith('br i1'):
            x, yes, no = parse(r'br i1 (\S+), label %(\S+), label %(\S+)', term)
            t, f = trace.guard(label, yes, no, pc, get(x, 1) == 1)
            push(yes, t)
            push(no, f)
        else:
            w, x, default, arms = parse(r'switch i(\d+) (\S+), label %(\S+) \[ (.*) \]', term)
            pattern = rf'i{w} (-?\d+), label %(\S+)'
            require(not re.sub(pattern, '', arms).strip(), term)
            cases = [(int(k), d) for k, d in re.findall(pattern, arms)]
            for d, p in trace.dispatch(label, pc, get(x, w), cases, default):
                push(d, p)
    require(trace.seen == blocks.keys(), 'disconnected LLVM block')
    return trace


def solve(domain, condition):
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(*domain, condition)
    status = solver.check()
    if status == z.unknown:
        raise RuntimeError('inconclusive SMT query: ' + solver.reason_unknown())
    return solver.model() if status == z.sat else None


def describe(model, bv):
    if bv is None:
        return None
    x = model.eval(bv, model_completion=True)
    return dict(width=bv.size(), hex=f'0x{x.as_long():0{(bv.size()+3)//4}x}',
                unsigned=x.as_long(), signed=x.as_signed_long())


def witness(inputs, src, dst, model):
    def active(p):
        return z.is_true(model.eval(p, model_completion=True))

    def outcome(trace):
        e = next((end for end in trace.ends if active(end.pc)), None)
        issues = [why for pred, why in trace.errors if active(pred)]
        if e is None:
            return dict(errors=issues + ['no terminal'])
        accesses = [dict(op=k, arg=p.arg, offset=p.offset, value=describe(model, v)) for k, p, v in e.accesses]
        # Never expose the arbitrary continuation value used to follow an
        # undefined path as a concrete return value.
        return dict(path=e.path, kind='undefined' if issues else e.kind,
                    value=None if issues else describe(model, e.value),
                    message=e.message, accesses=accesses, errors=issues,
                    edges=[k for k, guards in trace.edges.items() if active(z.Or(*guards))])

    return dict(inputs={k: describe(model, v) for k, v in inputs.variables.items()},
                chir=outcome(src), llvm=outcome(dst))


def different(a, b):
    if a is None or b is None:
        return a is not b
    return a.size() != b.size() or a != b


def access_diff(left, right):
    if len(left) != len(right):
        return True
    diffs = []
    for (ka, pa, va), (kb, pb, vb) in zip(left, right):
        if (ka, pa) != (kb, pb):
            return True
        diffs.append(different(va, vb))
    return z.Or(*diffs)


def validate(chir, llvm, name, mode):
    require(mode in ('wrapping', 'throwing'), mode)
    fn = chir.functions[name]
    symbol, types, result, _ = fn
    lowered = llvm.functions[symbol]
    require(lowered[0] == ('void' if result == 'Void' else 'i'+str(width(result))), symbol)
    inputs = Inputs(chir, llvm, types, lowered[1])
    src = chir_execution(chir, fn, inputs, mode)
    dst = llvm_execution(llvm, lowered, inputs)
    require(solve(inputs.domain, z.BoolVal(True)) is not None, 'vacuous domain')
    issues = []
    checks = {}
    edges = {}
    diagnostics = []
    op_counts = Counter(line.split(' = ')[-1].split()[0]
                        for rows in cfg(lowered[2], True).values() for line in rows)

    def check(key, bad, group=issues):
        model = solve(inputs.domain, bad)
        checks[key] = 'unsat' if model is None else 'sat'
        if model is not None:
            # A second SAT query only chooses a readable witness. The proof
            # above always covers all addresses satisfying the ABI relation.
            prefer = [base == 0x10000 * (i+1) for i, base in inputs.bases.items()]
            prefer += [x == 0x40000 for k, x in inputs.variables.items() if k.endswith('.nonnull')]
            if prefer:
                simple = solve(inputs.domain + prefer, bad)
                if simple is not None:
                    model = simple
            group.append(dict(obligation=key, **witness(inputs, src, dst, model)))

    for side, trace in [('CHIR', src), ('LLVM', dst)]:
        check(side+' totality', z.Not(z.Or(*[e.pc for e in trace.ends])))
        check(side+' definedness', z.Or(*[p for p, _ in trace.errors]))
    # Use the union, so deleting an edge cannot erase an obligation.
    for key in sorted(set(src.edges) | set(dst.edges)):
        a, b = z.Or(*src.edges.get(key, [])), z.Or(*dst.edges.get(key, []))
        diagnostic_edge = key.startswith('shift.overshift ')
        check('edge ' + key, z.Xor(a, b), diagnostics if diagnostic_edge else issues)
        edges[key] = ('reachable' if solve(inputs.domain, b) is not None else 'infeasible')
        require(key in src.edges and key in dst.edges or checks['edge '+key] == 'sat',
                'structural mismatch on a dead edge: ' + key)

    returns, exceptions, accesses, reasons = [], [], [], []
    for a in src.ends:
        for b in dst.ends:
            both = z.And(a.pc, b.pc)
            if a.kind != b.kind:
                exceptions.append(both)
            if a.kind == b.kind == 'return':
                returns.append(z.And(both, different(a.value, b.value)))
            if a.kind == b.kind == 'Arithmetic':
                expected = dict(zero='Divided by zero!', negative='Overshift: Negative shift count!',
                                large='Overshift: Value of right operand is greater than or equal to the width of left operand!')
                if expected[a.message] != b.message:
                    reasons.append(both)
            accesses.append(z.And(both, access_diff(a.accesses, b.accesses)))
    # Undefined paths have their own obligation. Do not compare placeholder
    # values on such paths or treat them as a distinct exception class.
    defined = z.Not(z.Or(*[pred for pred, _ in src.errors + dst.errors]))
    check('result', z.And(defined, z.Or(*returns)))
    check('exceptions', z.And(defined, z.Or(*exceptions)))
    check('memory', z.And(defined, z.Or(*accesses)))
    if any(e.kind == 'Arithmetic' for e in src.ends):
        check('arithmetic diagnostic', z.Or(*reasons), diagnostics)
    diagnostic_domain = None
    # For unsigned count parameters, characterize the whole misdiagnosed set,
    # independently of any particular satisfying assignment returned by Z3.
    if 'shift.overshift true -> shift.negative' in dst.edges and types[1].startswith('UInt'):
        count = inputs.cargs[1]
        top = 1 << (count.size()-1)
        if solve(inputs.domain, z.Xor(z.UGE(count, top), z.Or(*reasons))) is None:
            diagnostic_domain = [top, 2*top-1]
    return dict(function=name, symbol=symbol, parameters=types, result=result,
                diagnostic_count_interval=diagnostic_domain,
                status='counterexample' if issues else ('diagnostic mismatch' if diagnostics else 'proved'),
                chir_blocks=len(src.seen), llvm_blocks=len(dst.seen), paths=len(dst.ends),
                instructions=dict(op_counts), layouts=inputs.layouts, edges=edges,
                checks=checks, failures=issues, diagnostics=diagnostics)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('chir', type=Path)
    parser.add_argument('llvm', type=Path)
    parser.add_argument('--mode', required=True, choices=['wrapping', 'throwing'])
    parser.add_argument('--function')
    opts = parser.parse_args()
    ch, ll = Chir(opts.chir.read_text()), LLVM(opts.llvm.read_text())
    names = [opts.function] if opts.function else ch.functions
    results = [validate(ch, ll, n, opts.mode) for n in names]
    print(json.dumps(results, indent=2))
    raise SystemExit(int(any(r['status'] != 'proved' for r in results)))
