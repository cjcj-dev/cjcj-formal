"""Layout theorems: struct offsets / alignment arithmetic computed from the types and constants in the sources.

natural(...) is the data-layout rule offset[i+1] = alignTo(offset[i] + size[i], align[i+1]); scalars use natural alignment and
pointers size/align P.  The struct body comes from GetOrCreateTypeInfoType, the expected offsets from RuntimeLayout.cj and
CangjieRuntimeLayout.h, so a disagreement between any two of the three files is a SAT result.
"""
import re, z3
from paired_smt import check_z3
CJ, LL = ('c', 'packages/codegen/src/RuntimeLayout.cj'), ('l', 'llvm/include/llvm/CodeGen/CangjieRuntimeLayout.h')
SCALAR = {'i8Ty': 1, 'i16Ty': 2, 'i32Ty': 4}

def consts(text, cj):
    pat = r'static let (\w+): \w+ = (\d+)(?:u64)?\b' if cj else r'constexpr unsigned (\w+) = (\d+);'
    return {k: int(v) for k, v in re.findall(pat, text)}
def align_to(x, a): return ((x + a - 1) / a) * a
def natural(body, P):
    """constraints, offset variables, size of struct"""
    cs, off, end, mx = [], [], z3.IntVal(0), z3.IntVal(1)
    for i, ty in enumerate(body):
        sz = z3.IntVal(SCALAR[ty]) if ty in SCALAR else P
        o = z3.Int(f'off{i}'); cs.append(o == align_to(end, sz)); off.append(o); end = o + sz; mx = z3.If(sz > mx, sz, mx)
    size = z3.Int('size'); cs.append(size == align_to(end, mx)); return cs, off, size

def run(cs, bad, ms):
    s = z3.Solver(); s.set('timeout', ms); s.add(*cs)
    if check_z3(s, initial_timeout=ms) != z3.sat: return 'vacuous', None
    s.add(bad); r = check_z3(s, initial_timeout=ms); return str(r), s.model() if r == z3.sat else None

def typeinfo(m, text, cj, ll, ms):
    asg = re.findall(r'body\[TypeInfoLayout\.(\w+)Index\] = (\w+)', text)
    P = z3.Int('P'); field = m['pat']
    def theorem(asg, cj, ll):
        body = [None] * cj['FieldCount']
        for name, ty in asg: body[cj[name + 'Index']] = ty
        if None in body: return None
        cs, off, size = natural(body, P); cs.append(P == 8)
        if field == '*size': return cs, z3.Or(size != cj['TypeInfoSize'], size != ll['TypeInfoSize'])
        return cs, z3.Or(off[cj[field + 'Index']] != cj[field + 'Offset'], off[ll[field + 'Index']] != ll[field + 'Offset'])
    t = theorem(asg, cj, ll)
    if t is None: return 'body not fully populated', None
    r, model = run(*t, ms)
    if r != 'unsat': return f'{r} {model}', None
    swap = {'i8Ty': 'i32Ty', 'i16Ty': 'i32Ty', 'i32Ty': 'i8PtrTy'}
    for k, (name, ty) in enumerate(asg):                    # negative control: one field given the next wider type
        a = list(asg); a[k] = (name, swap.get(ty, 'i8Ty'))
        if run(*theorem(a, cj, ll), ms)[0] == 'sat': return None, f'body[{name}Index] = {a[k][1]} instead of {ty}'
    return 'no mutant killed', None

def arithmetic(m, text, ms):
    """AlignedUpTo: the parsed return expression is an aligned, tight upper bound"""
    expr = re.search(r'return (\(\(offset.*)', text).group(1).replace('u64', '')
    offset, align = z3.Ints('offset align'); pre = [offset >= 0, align > 0]
    spec = {'multiple': lambda r: r % align == 0, 'upper_bound': lambda r: r >= offset, 'tight': lambda r: r < offset + align}[m['pat']]
    ev = lambda e: eval(e, {'__builtins__': {}}, dict(offset=offset, align=align))
    r, model = run(pre, z3.Not(spec(ev(expr))), ms)
    if r != 'unsat': return f'{r} {model}', None
    for a, b in ((' - 1', ''), (' + align', ''), (') * align', ')'), (' - 1', ' + 1')):
        if a in expr and run(pre, z3.Not(spec(ev(expr.replace(a, b, 1)))), ms)[0] == 'sat': return None, f'`{a.strip()}` -> `{b.strip()}` in {expr}'
    return 'no mutant killed', None

def headers(m, cj, ll, ms):
    """array/object header: the two files agree and the array payload is aligned for every scalar element"""
    H, Lo, A, H2, Lo2, A2 = z3.Ints('ObjHdr LenOff ArrHdr llObjHdr llLenOff llArrHdr')
    def theorem(c, l):
        cs = [H == c['ObjectHeaderSize'], Lo == c['ArrayLengthOffset'], A == c['ArrayHeaderSize'], H2 == l['ObjectHeaderSize'], Lo2 == l['ArrayLengthOffset'], A2 == l['ArrayHeaderSize']]
        return cs, z3.Not({'agree': z3.And(H == H2, Lo == Lo2, A == A2), 'length_follows_header': z3.And(Lo == H, A == Lo + 8, Lo2 == H2, A2 == Lo2 + 8),
                          'payload_aligned': z3.And(A % 8 == 0, A2 % 8 == 0, H % 8 == 0, H2 % 8 == 0)}[m['pat']])
    r, model = run(*theorem(cj, ll), ms)
    if r != 'unsat': return f'{r} {model}', None
    bad = dict(ll, ArrayHeaderSize=ll['ArrayHeaderSize'] - 4)
    return (None, 'ArrayHeaderSize = 12 in CangjieRuntimeLayout.h') if run(*theorem(cj, bad), ms)[0] == 'sat' else ('no mutant killed', None)

def closure_cfg(m, text, ms):
    """CFG the closure-adapter factory emits: which facts hold on the block that returns the input unchanged"""
    facts = {'inputVal': z3.Bool('input_is_null'), 'superTi': z3.Bool('super_ti_equals_expected'), 'slot1': z3.Bool('slot1_is_null')}
    def theorem(t):
        cond, br, cur = {}, {}, None
        for line in t.split('\n'):
            if g := re.search(r'let (\w+) = builder\.CreateICmp\(LLVMIntPredicate\.(EQ|NE), (\w+),', line): cond[g[1]] = facts[g[3]] if g[2] == 'EQ' else z3.Not(facts[g[3]])
            if g := re.search(r'SetInsertPoint\((\w+)\)', line): cur = g[1]
            if g := re.search(r'CreateCondBr\((\w+), (\w+), (\w+)\)', line): br[cur] = cond[g[1]], g[2], g[3]
        reach = {}
        def go(b, pc):
            reach[b] = z3.Or(reach.get(b, z3.BoolVal(False)), pc)
            if b in br: c, x, y = br[b]; go(x, z3.And(pc, c)); go(y, z3.And(pc, z3.Not(c)))
        go('fastEntryBB', z3.BoolVal(True)); fast, slow = reach['fastRetBB'], reach['slowBB']
        load = reach['checkTiBB']
        return {'returns_nonnull': ([fast], facts['inputVal']), 'returns_matching_type': ([fast], z3.Not(facts['superTi'])), 'returns_instantiated': ([fast], facts['slot1']),
                'typeinfo_load_nonnull': ([load], facts['inputVal']), 'fast_or_slow_exactly_once': ([], z3.Not(z3.Xor(fast, slow)))}[m['pat']]
    r, model = run(*theorem(text), ms)
    if r != 'unsat': return f'{r} {model}', None
    for a, b in (('Predicate.EQ, inputVal', 'Predicate.NE, inputVal'), ('Predicate.EQ, superTi', 'Predicate.NE, superTi'), ('Predicate.NE, slot1', 'Predicate.EQ, slot1'), ('(hasInst, fastRetBB, slowBB)', '(hasInst, fastRetBB, checkSlotDead)')):
        if run(*theorem(text.replace(a, b)), ms)[0] == 'sat': return None, f'{a} -> {b}'
    return 'no mutant killed', None

def alloc_math(m, function, source, ms):
    """fast array path of lowerDynamicAllocation in 64-bit words, against the exact 96-bit size"""
    f = m['file']; fn, row = function('c', f, m['fn']); body = '\n'.join(source('c', f)[0].split('\n')[row['line'] - 1:row['line'] + 145])
    mx = re.search(r'constexpr \w+ MaxArrayFast = ([^;]+);', '\n'.join(source(*x)[0] for x in (('c', f), ('c', 'llvm_passes/include/cjcj/Transforms/Scalar/CJFillMetadata.h')))); hdr = consts(source(*LL)[0], False)['ArrayHeaderSize']
    MAX = eval(re.sub(r'(?<=\d)[uUlL]+', '', mx[1]), {'__builtins__': {}}, {'ArrayHeadSize': hdr, 'ObjectHeadSize': 8})
    n, w = z3.BitVec('length', 64), z3.BitVec('width', 32); ext = lambda x: z3.ZeroExt(96 - x.size(), x); exact = ext(w) * ext(n)  # 32x64 bits: exact in 96
    def theorem(t):
        lim = re.search(r'constexpr unsigned Limit = MaxArrayFast( - ArrayHeadSize)?;', t); L = MAX - (hdr if lim[1] else 0); g = [w != 0]; pay = z3.Extract(63, 0, exact) if m['pat'] == 'covers' else z3.BitVec('payload', 64)  # aligned/bounded hold for any payload word
        if 'CreateICmpULE(Arg, B.getInt64(Limit))' in t: g.append(z3.ULE(n, L))
        if 'CreateICmpULE(Payload, B.getInt64(Limit))' in t: g.append(z3.ULE(pay, L))
        k = re.search(r'CreateAdd\(Payload, B\.getInt64\(ArrayHeadSize( \+ (\d+))?\)\), B\.getInt64\((-?\d+)\)', t); add, mask = hdr + int(k[2] or 0), int(k[3])
        size = (pay + add) & z3.BitVecVal(mask, 64)
        return g, z3.Not({'aligned': size & 7 == 0, 'covers': z3.UGE(ext(size), exact + hdr), 'bounded': z3.ULE(size, MAX)}[m['pat']])
    r, model = run(*theorem(body), ms)
    if r != 'unsat': return f'{r} {model}', None
    for a, b in (('CreateICmpULE(Arg, B.getInt64(Limit))', 'getTrue()'), ('ArrayHeadSize + 7', 'ArrayHeadSize'), ('B.getInt64(-8)', 'B.getInt64(-4)'), ('CreateICmpULE(Payload, B.getInt64(Limit))', 'getTrue()')):
        assert a in body, a
        r, model = run(*theorem(body.replace(a, b)), ms)
        if r == 'sat': return None, f'{a} -> {b}; {model}'.replace('\n', '')
    return 'no mutant killed', None

def extension_flag(m, text, ms):
    """ExtensionDefFlag: each input is recoverable from the encoded word"""
    F = z3.BitVec('flag', 64); direct, same = z3.Bools('direct same_root')
    def theorem(t):
        b = [int(x, 2) for x in re.findall(r'0b([01]+)u64', t)]
        cs = [F == b[0] | z3.If(direct, z3.BitVecVal(b[1], 64), 0) | z3.If(same, z3.BitVecVal(b[2], 64), 0)]
        return cs, z3.Not({'direct_bit': (F & 0x80 != 0) == direct, 'package_bits': (F & 6 == 6) == same, 'valid_bit': F & 1 == 1, 'fits_i8': z3.ULT(F, 256)}[m['pat']])
    r, model = run(*theorem(text), ms)
    if r != 'unsat': return f'{r} {model}', None
    for a, b in (('0b10000000', '0b00000110'), ('0b00000110', '0b10000000'), ('0b00000001', '0b00000000'), ('0b10000000', '0b100000000')):
        if run(*theorem(text.replace(a, b)), ms)[0] == 'sat': return None, f'{a} -> {b}'
    return 'no mutant killed', None

def extension_def(m, text, function, source, ms):
    """the initializer built by GetEmptyExtensionDefContent has the layout of %ExtensionDef for 4- and 8-byte pointers"""
    f2 = 'packages/codegen/src/InterfaceExtensionDef.cj'; _, row = function('c', f2, 'GetEmptyExtensionDefContent')
    init = '\n'.join(source('c', f2)[0].split('\n')[row['line'] - 1:row['line'] + 25]); init = init[:init.index('return defConstants')]
    body = re.findall(r'body\.add\((\w+)\)', text); vals = ['i8PtrTy' if 'GetTargetType' in x else re.search(r'(i\w+)Type', x)[1] + 'Ty' for x in init.split('defConstants.add(')[1:]]
    P = z3.Int('P')
    def theorem(a, b):
        if len(a) != len(b): return [], z3.BoolVal(True)
        c1, o1, s1 = natural(a, P); sub = lambda e: z3.substitute(e, *[(v, z3.Int('i_' + str(v))) for v in o1 + [s1]])
        c2, o2, s2 = natural(b, P)
        return c1 + [sub(c) for c in c2] + [z3.Or(P == 4, P == 8)], z3.Or(s1 != sub(s2), *[x != sub(y) for x, y in zip(o1, o2)])
    r, model = run(*theorem(body, vals), ms)
    if r != 'unsat': return f'{r} {model}', None
    bad = list(vals); bad[1] = 'i16Ty'
    return (None, 'second constant i8 -> i16 in GetEmptyExtensionDefContent') if run(*theorem(body, bad), ms)[0] == 'sat' else ('no mutant killed', None)

def check(m, function, source, ms):
    fn, row = function(m['repo'], m['file'], m['fn']); lines = source(m['repo'], m['file'])[0].split('\n')
    text = '\n'.join(lines[row['line'] - 1:row['line'] + 60]); text = text[:text.find('\n    }\n') if m['spec'] == 'typeinfo' else None]
    cj, ll = consts(source(*CJ)[0], True), consts(source(*LL)[0], False)
    special = {'alloc_math': lambda: alloc_math(m, function, source, ms), 'closure_cfg': lambda: closure_cfg(m, text, ms), 'extension_flag': lambda: extension_flag(m, text[:text.index('return flag')], ms), 'extension_def': lambda: extension_def(m, text[:text.index('return result')], function, source, ms)}
    err, neg = special[m['spec']]() if m['spec'] in special else typeinfo(m, text, cj, ll, ms) if m['spec'] == 'typeinfo' else arithmetic(m, text, ms) if m['spec'] == 'alignup' else headers(m, cj, ll, ms)
    if err: return m['id'], False, err, '', None
    return m['id'], True, f"{m['fn']}@{row['line']}: {m['spec']} {m['pat']}", neg, row
