"""CHIR translation. Layout primitives and LLVM executor adapted from chir_to_llvm_tv."""
from collections import defaultdict
from dataclasses import dataclass
import operator
import re
import z3 as z

LIMIT = 16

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
    if w == x.size():
        return x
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


def niche(t):
    return t.startswith(OPTION + '<Ref<')


class LLVM:
    def __init__(self, text):
        require(re.search(r'target datalayout = "e-m:e-i64:64(?:-i128:128)?-f80:128-n8:16:32:64-S128"', text)
                and 'target triple = "x86_64-unknown-linux-gnu"' in text, 'unsupported target')
        self.ranges = {ref: (int(w), int(lo), int(hi)) for ref, w, lo, hi in re.findall(
            r'^!(\d+) = !\{i(\d+) (-?\d+), i\2 (-?\d+)\}', text, re.M)}
        self.types = dict(re.findall(r'^(%\S+) = type (.+)$', text, re.M))
        self.functions = {}
        for result, symbol, params, body in re.findall(
                r'^define (?:noundef )?(i\d+|void) @"?(_CN[^" (]+)"?\(([^\n]*)\) #[^\n]*\{\n(.*?)^\}',
                text, re.M | re.S):
            require('@' + symbol not in self.functions, symbol)
            self.functions['@' + symbol] = (result, parts(params), body)

    def layout(self, ty):
        if ty in (PTR, "ptr"):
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


def cfg(body):
    blocks = {}
    pending = ''
    for raw in body.splitlines():
        line = re.split(r';|, !', raw)[0].strip()
        if '!range ' in raw:
            line += ' range ' + re.search(r'!range !(\d+)', raw)[1]
        if not line:
            continue
        if line.endswith(':'):
            label = line[:-1]
            require(label not in blocks, label)
            blocks[label] = current = []
        elif line.startswith('to label '):
            require(current[-1].startswith('invoke '), line)
            current[-1] += ' ' + line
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


PREDICATES = dict(eq=operator.eq, ne=operator.ne, slt=operator.lt, sle=operator.le,
                  sgt=operator.gt, sge=operator.ge, ult=z.ULT, ule=z.ULE, ugt=z.UGT, uge=z.UGE)
BINARY = dict(add=operator.add, sub=operator.sub, mul=operator.mul, shl=operator.lshift,
              lshr=z.LShR, ashr=operator.rshift, sdiv=operator.truediv, udiv=z.UDiv, srem=z.SRem, urem=z.URem,
              **{'and': operator.and_, 'or': operator.or_, 'xor': operator.xor})


def llvm_execution(module, fn, inputs):
    result, _, body = fn
    blocks = cfg(body)
    trace = Trace()
    stack = [(next(iter(blocks)), z.BoolVal(True), inputs.largs.copy(), {}, [], ())]

    while stack:
        label, pc, env, mem, accesses, path = stack.pop()
        pc = z.simplify(pc)
        if z.is_false(pc):
            continue
        if path.count(label) >= LIMIT:
            trace.fail_if(pc, True, 'LLVM visit cutoff')
            continue
        prev = path[-1] if path else None
        incoming_env = env.copy()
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
            # Only synchronous arithmetic helpers can unwind in this subset.
            if inst == 'landingpad token':
                require(env.get('pending'), 'landingpad without exception')
                continue
            if inst == 'catch ptr null':
                continue
            if inst == 'call ptr @llvm.cj.get.exception.wrapper()':
                env[out] = env.pop('pending')
                continue
            if inst.startswith('call ptr addrspace(1) @llvm.cj.post.throw.exception'):
                x, = parse(r'call ptr addrspace\(1\) @llvm\.cj\.post\.throw\.exception\(ptr (%\S+)\)', inst)
                env[out] = env[x]
                continue
            if inst.startswith('load ptr,'):
                x, = parse(r'load ptr, ptr addrspace\(1\) (%\S+), align 8', inst)
                env[out] = env[x]
                continue
            if inst.startswith('call i1 @llvm.cj.is.subtype'):
                x, kind = parse(r'call i1 @llvm\.cj\.is\.subtype\(ptr (%\S+), ptr @"std.core:(Arithmetic|Overflow)Exception.ti"\)', inst)
                env[out] = literal(int(env[x] == kind), 1)
                continue
            if inst.startswith('call void @llvm.cj.throw.exception'):
                x, = parse(r'call void @llvm\.cj\.throw\.exception\(ptr addrspace\(1\) (%\S+)\) #\d+', inst)
                exception = (env[x], '')
                continue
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
                        raise ValueError('write to immutable argument')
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
                if op in ('sdiv', 'udiv', 'srem', 'urem'):
                    trace.fail_if(pc, b == 0, 'LLVM division by zero')
                    if op in ('sdiv', 'srem'):
                        trace.fail_if(pc, z.And(a == -(1 << (int(w)-1)), b == -1), 'signed division/remainder overflow')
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
                # All phis read the state on entry, including a previous
                # iteration's value of another phi in this block.
                operand = values[prev]
                value = incoming_env[operand] if operand.startswith('%') else get(operand, w)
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
                exception = (kind, key)
                continue
            else:
                raise ValueError(line)
            require(out, line)
            env[out] = value

        term = blocks[label][-1]
        require(exception is None or term == 'unreachable', term)
        if term.startswith('invoke '):
            call, _, dest = parse(r'invoke (.*) to label %(\S+) unwind label %(\S+)', term)
            if call.startswith('void @llvm.cj.throw.exception'):
                x, = parse(r'void @llvm\.cj\.throw\.exception\(ptr addrspace\(1\) (%\S+)\) #\d+', call)
                env['pending'] = env[x]
            else:
                kind, = parse(r'void @"rt\$Create(Arithmetic|Overflow)Exception_msg\.cold\.[^"]+"\(\)', call)
                env['pending'] = kind
            push(dest, trace.edge(label, 'unwind', dest, pc))
        elif term == 'unreachable':
            if exception is None:
                trace.fail_if(pc, True, 'reachable LLVM unreachable')
                continue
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
    return trace


