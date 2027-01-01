"""Wasm translation. Layout primitives and LLVM executor adapted from chir_to_llvm_tv."""
from collections import defaultdict
from dataclasses import dataclass
import operator
import re
import z3 as z
import contracts as sdk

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
    if t in ('IntNative', 'UIntNative'):
        return 32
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
        self.layout_string, = re.findall(r'^target datalayout = "([^"]+)"$', text, re.M)
        self.triple, = re.findall(r'^target triple = "([^"]+)"$', text, re.M)
        require(self.layout_string == 'e-m:e-p:32:32-p10:8:8-p20:8:8-i64:64-n32:64-S128-ni:1:10:20'
                and self.triple == 'wasm32-unknown-unknown', 'unsupported target')
        self.ranges = {ref: (int(w), int(lo), int(hi)) for ref, w, lo, hi in re.findall(
            r'^!(\d+) = !\{i(\d+) (-?\d+), i\2 (-?\d+)\}', text, re.M)}
        self.types = dict(re.findall(r'^(%\S+) = type (.+)$', text, re.M))
        self.functions = {}
        for result, symbol, params, body in re.findall(
                r'^define (?:internal )?(?:noundef )?(i\d+|void) @"?(_CN[^" (]+)"?\(([^\n]*)\) #[^\n]*\{\n(.*?)^\}',
                text, re.M | re.S):
            require('@' + symbol not in self.functions, symbol)
            self.functions['@' + symbol] = (result, parts(params), body)

    def layout(self, ty):
        if ty in (PTR, "ptr"):
            return scalar(32)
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
    arg: int | str
    offset: object = 0
    slot_index: object = None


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
    probe = getattr(inputs, "array_type", None)
    result, _, body = fn
    blocks = cfg(body)
    trace = Trace()
    stack = [(next(iter(blocks)), z.BoolVal(True), inputs.largs.copy(), {}, [], ())]

    while stack:
        label, pc, env, mem, accesses, path = stack.pop()
        pc = z.simplify(pc)
        if z.is_false(pc):
            continue
        if path.count(label) >= (2 if probe else LIMIT):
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

        def stack_access(p, w, al):
            size, guaranteed, cells = mem[p.arg]
            trace.fail_if(pc, al > guaranteed or p.offset % al != 0, 'stack alignment')
            trace.fail_if(pc, p.offset < 0 or p.offset*8+w > size*8, 'stack bounds')
            return cells

        def store(p, value, al, defined=True):
            w = value.size()
            cells = stack_access(p, w, al).copy()
            # Path-local byte writes. i1 occupies one byte in this ABI.
            for i in range((w+7)//8):
                cells[p.offset+i] = (value, i, defined)
            mem[p.arg] = (*mem[p.arg][:2], cells)

        def load(p, w, al):
            if p.arg in mem:
                cells = stack_access(p, w, al)
                # A complete store/load round trip preserves the original
                # expression DAG. Splitting recurrences into slices here can
                # otherwise force exponential carry reasoning during replay.
                n = (w+7)//8
                entries = [cells.get(p.offset+i, (literal(0, 8), 0, False)) for i in range(n)]
                value, _, initialized = entries[0]
                if value.size() == w and all(v is value and j == i for i,(v,j,_) in enumerate(entries)):
                    if initialized is not True:
                        trace.fail_if(pc, z.Not(initialized), 'uninitialized stack load')
                    return value
                pieces = []
                for v, j, defined in entries:
                    byte = z.Extract(min(v.size()-1, j*8+7), j*8, v)
                    if defined is not True:
                        trace.fail_if(pc, z.Not(defined), 'uninitialized stack load')
                    if byte.size() < 8 and w != 1:
                        trace.fail_if(pc, True, 'uninitialized high bits')
                        byte = resize(byte, 8, False)
                    pieces.append(byte)
                return z.simplify(resize(z.Concat(*reversed(pieces)) if len(pieces)>1 else pieces[0], w, False))
            address = inputs.bases[p.arg] + p.offset
            trace.fail_if(pc, address & (al-1) != 0, 'misaligned load')
            if p.arg == 'array':
                return inputs.read_slot(p, w, trace, pc)
            if p.offset < 0 or p.offset*8+w > inputs.images[p.arg].size():
                trace.fail_if(pc, True, 'out-of-bounds load')
                return literal(0, w)
            if not probe:
                inputs.check_payload(p, w, trace, pc)
            v = inputs.read(p, w)
            accesses.append(('read', p, v))
            return v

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
                x, = parse(r'load ptr, ptr addrspace\(1\) (%\S+), align 4', inst)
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
                ty, al = parse(r'alloca (\S+), align (\d+)', inst)
                size = module.layout(ty).size
                mem[out] = (size, int(al), {})
                env[out] = Pointer(out)
                continue
            if op == 'addrspacecast':
                ref, = parse(r'addrspacecast ptr (%\S+) to ptr addrspace\(1\)', inst)
                env[out] = env[ref]
                continue
            if op == 'getelementptr':
                ty, base, *idx = parts(re.sub(r'^getelementptr (?:inbounds )?(?:nuw )?', '', inst))
                p = env[parse(r'ptr(?: addrspace\(1\))? (%\S+)', base)[0]]
                if probe and z.is_bv(p):
                    trace.fail_if(pc, p != inputs.array, 'wrong raw array base')
                    p = Pointer('array', literal(0, 32))
                index = p.slot_index
                if probe and ty == inputs.array_type:
                    require(p.arg == 'array' and idx[:2] == ['i32 0', 'i32 1'] and len(idx) == 3, inst)
                    index = get(parse(r'i32 (\S+)', idx[2])[0], 32)
                    trace.fail_if(pc, z.UGE(index, inputs.capacity), 'slot index outside allocation')
                    # The array header precedes the flexible array of records.
                    delta = inputs.payload_offset + index * inputs.stride
                else:
                    ix = [int(parse(r'i32 (-?\d+)', s)[0]) for s in idx]
                    layout = module.layout(ty)
                    delta = ix[0]*layout.size + layout.at(ix[1:])[0]
                    if ' nuw ' in inst:
                        trace.fail_if(pc, delta < 0 or delta >= 1 << 32, 'GEP nuw')
                    if ' inbounds ' in inst:
                        trace.fail_if(pc, not -(1<<31) <= delta < (1<<31), 'GEP signed offset')
                    delta = (delta + (1<<31)) % (1<<32) - (1<<31)
                ptr = Pointer(p.arg, p.offset + delta, index)
                if ptr.arg == 'array':
                    trace.fail_if(pc, z.UGT(ptr.offset, inputs.array_bytes), 'array GEP')
                else:
                    size = mem[p.arg][0] if p.arg in mem else inputs.images[p.arg].size()//8
                    trace.fail_if(pc, not (0 <= ptr.offset <= size), 'out-of-bounds GEP')
                if p.arg not in mem and (' inbounds ' in inst or ' nuw ' in inst):
                    # One-past pointers must also be representable in 32 bits.
                    base = inputs.bases[p.arg]
                    trace.fail_if(pc, z.ULT(base + ptr.offset, base), 'GEP address wrap')
                env[out] = ptr
                continue
            if inst.startswith('call void @llvm.cj.memset.'):
                ref, length = parse(r'call void @llvm.cj.memset.p0\(ptr align 8 (%\S+), i8 0, i64 (\d+), i1 false\)', inst)
                require(mem[ref][:2] == (int(length), 8), inst)
                for i in range(int(length)):
                    store(Pointer(ref, i), literal(0, 8), 1)
                continue
            if inst.startswith('call void @llvm.cj.copy.no.ref.struct.i32'):
                dest, src, count = parse(r'call void @llvm.cj.copy.no.ref.struct.i32\(ptr (%\S+), ptr (%\S+), i32 (\d+)\)', inst)
                store(env[dest], load(env[src], int(count)*8, 1), 1)
                continue
            if inst.startswith('call void @llvm.cj.gcread.struct.i32'):
                dest, obj, src = parse(r'call void @llvm.cj.gcread.struct.i32\(ptr (%\S+), ptr addrspace\(1\) (%\S+), ptr addrspace\(1\) (%\S+), i32 24\)', inst)
                require(probe and env[obj].arg == env[src].arg, inst)
                store(env[dest], load(env[src], 192, 1), 1)
                continue
            if inst.startswith('call void '+sdk.WRITE+'('):
                unit, ref, word = parse(r'call void @_CNat13DefaultHasher5writeHl\(ptr noalias writable sret\(%Unit.Type\) (%\S+), ptr addrspace\(1\) (%\S+), ptr addrspace\(1\) null, i64 (\S+), ptr @"std.core:DefaultHasher.ti"\)', inst)
                require(mem[unit][0] == 0, inst)
                store(env[ref], sdk.write(load(env[ref], 64, 8), get(word, 64)), 8)
                continue
            if inst.startswith('call i1 @_CNat6String'):
                method, a, b = parse(r'call i1 @_CNat6String10(equalBytes|sameVector)HRNatY0_E\(ptr (%\S+), ptr (%\S+), ptr @"std.core:String.ti"\)', inst)
                args = []
                for ref in (a, b):
                    p = env[ref]
                    args.extend(load(Pointer(p.arg, p.offset+k), 32, 1) for k in (0,4,8))
                env[out] = sdk.abstract(method, 1, *args)
                continue
            if inst == 'load i1, ptr @_CNat17IS_SIMD_SUPPORTEDE, align 1':
                env[out] = sdk.SIMD
                continue
            if inst.startswith('call i1 '+sdk.CONTAINS+'('):
                recv, key = parse(r'call i1 @_CNac7HashMapIliE8containsHl\(ptr addrspace\(1\) (%\S+), i64 (\S+), ptr @"std.collection:HashMap<Int64,Int32>.ti"\)', inst)
                env[out] = ~sdk.lookup(get(recv, 32), get(key, 64))[0]
                continue
            if inst.startswith('call void '+sdk.GET+'('):
                dest, recv, key = parse(r'call void @_CNac7HashMapIliE3getHl\(ptr noalias writable sret\(%"enum.std.core:Option<Int32>"\) (%\S+), ptr addrspace\(1\) (%\S+), i64 (\S+), ptr @"std.collection:HashMap<Int64,Int32>.ti"\)', inst)
                none, payload = sdk.lookup(get(recv, 32), get(key, 64))
                store(env[dest], none, 1)
                store(Pointer(dest, 4), payload, 4, none == 0)
                continue
            if op in ('load', 'store'):
                inst, _, range_ref = inst.partition(' range ')
                ty, val, ptr, al = parse(r'(?:load|store) (i\d+|ptr addrspace\(1\))(?: (\S+?))?, ptr(?: addrspace\(1\))? (%\S+), align (\d+)', inst)
                w, al = (32 if ty == PTR else int(ty[1:])), int(al)
                if op == 'store':
                    store(env[ptr], get(val, w), al)
                else:
                    env[out] = load(env[ptr], w, al)
                if range_ref:
                    bits, lo, hi = module.ranges[range_ref]
                    hi %= 1 << bits
                    require(op == 'load' and bits == w and 0 <= lo < hi, line)
                    trace.fail_if(pc, z.Or(z.ULT(env[out], lo), z.UGE(env[out], hi)), 'load !range violation')
                continue
            if op == 'icmp':
                pred, ty, x, y = parse(r'icmp (\w+) (i\d+|ptr addrspace\(1\)) (\S+), (\S+)', inst)
                w = 32 if ty == PTR else int(ty[1:])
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


