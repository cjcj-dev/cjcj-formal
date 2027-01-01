"""Values and operators of the Cangjie subset over Z3 bit-vectors (concrete values stay Python ints)."""
import re, zlib, operator
import z3
from front import Src
_S = None
def src():
    global _S
    if _S is None: _S = Src()
    return _S
class Unsupported(Exception): pass
class I:
    """Integer: v Python int or BitVec, w width (None = untyped literal), s signed."""
    __slots__ = ('v', 'w', 's')
    def __init__(x, v, w=64, s=False):
        x.v, x.w, x.s = (v & ((1 << w) - 1) if isinstance(v, int) and w else v), w, bool(s)
    def z(x): return z3.BitVecVal(x.v, x.w or 64) if isinstance(x.v, int) else x.v
    def __repr__(x): return 'I(%s:%s)' % (x.v, x.w)
class P:
    __slots__ = ('a', 'ty')
    def __init__(x, a, ty): x.a, x.ty = a, ty
class O:
    def __init__(x, ty, f, near): x.ty, x.f, x.near = ty, f, near
    def copy(x): return O(x.ty, {k: cp(v) for k, v in x.f.items()}, x.near)
class Cell:
    """Address-taken local or array: lives in memory."""
    def __init__(x, a, ty, n=None): x.a, x.ty, x.n = a, ty, n
def cp(v): return v.copy() if isinstance(v, O) else v
IT = {'UInt8': (8, 0), 'UInt16': (16, 0), 'UInt32': (32, 0), 'UInt64': (64, 0), 'UIntNative': (64, 0), 'Int8': (8, 1), 'Int16': (16, 1),
      'Int32': (32, 1), 'Int64': (64, 1), 'IntNative': (64, 1), 'Bool': (8, 0)}
def bv(n, w=64, s=False): return I(z3.BitVec(n, w), w, s)
def simp(v):
    v = z3.simplify(v)
    if z3.is_bv_value(v): return v.as_long()
    if z3.is_true(v): return True
    if z3.is_false(v): return False
    return v
def zb(b): return z3.BoolVal(b) if isinstance(b, bool) else b
def sgn(v, w): return v - (1 << w) if v >> (w - 1) else v
def conv(x, w, s=False):
    if isinstance(x, P): x = x.a
    if isinstance(x, bool): x = I(int(x), 8)
    if isinstance(x, int): x = I(x, None)
    if x.w is None or isinstance(x.v, int): return I(x.v if not (x.w and x.s) else sgn(x.v, x.w), w, s)
    if w == x.w: return I(x.v, w, s)
    if w < x.w: return I(simp(z3.Extract(w - 1, 0, x.v)), w, s)
    return I(simp(z3.SignExt(w - x.w, x.v) if x.s else z3.ZeroExt(w - x.w, x.v)), w, s)
CMP = {'==': operator.eq, '!=': operator.ne, '<': operator.lt, '<=': operator.le, '>': operator.gt, '>=': operator.ge}
def binop(op, a, b):
    if isinstance(a, int) and not isinstance(a, bool): a = I(a, None)
    if isinstance(b, int) and not isinstance(b, bool): b = I(b, None)
    if isinstance(a, bool) or isinstance(b, bool) or z3.is_expr(a):
        r = simp(zb(a) == zb(b)); return r if op == '==' else simp(z3.Not(zb(r)))
    if isinstance(a, P) and isinstance(b, P): a, b = a.a, b.a
    if isinstance(a, P): return P(binop(op, a.a, conv(binop('*', conv(b, 64, True), I(size(a.ty), 64, True)), 64)), a.ty)
    if op in ('<<', '>>'):
        w, s = a.w or 64, a.s; a, b = conv(a, w, s), conv(b, w)
    else:
        w = a.w or b.w; s = a.s if a.w else b.s
        if a.w and b.w and a.w != b.w: raise Unsupported('width mix %s %s %s' % (op, a.w, b.w))
        if w: a, b = conv(a, w, s), conv(b, w, s)
    if isinstance(a.v, int) and isinstance(b.v, int):
        x, y = a.v, b.v
        if w and s and op not in ('&', '|', '^', '<<'): x, y = sgn(x, w), sgn(y, w)
        if op in CMP: return CMP[op](x, y)
        if op in ('/', '%'):
            if y == 0: raise Unsupported('div0')
            q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1); r = q if op == '/' else x - y * q
        else: r = {'+': x + y, '-': x - y, '*': x * y, '&': x & y, '|': x | y, '^': x ^ y}.get(op)
        if op == '<<': r = x << y if y < 64 else 0
        if op == '>>': r = x >> min(y, 64)
        return I(r, w, s)
    x, y = a.z(), b.z()
    if op in CMP:
        if op in ('==', '!='): r = CMP[op](x, y)
        elif s: r = CMP[op](x, y)
        else: r = {'<': z3.ULT, '<=': z3.ULE, '>': z3.UGT, '>=': z3.UGE}[op](x, y)
        return simp(r)
    if op == '+': r = x + y
    elif op == '-': r = x - y
    elif op == '*': r = x * y
    elif op == '&': r = x & y
    elif op == '|': r = x | y
    elif op == '^': r = x ^ y
    elif op == '<<': r = x << y
    elif op == '>>': r = x >> y if s else z3.LShR(x, y)
    elif op == '/': r = x / y if s else z3.UDiv(x, y)
    else: r = z3.SRem(x, y) if s else z3.URem(x, y)
    return I(simp(r), w, s)
def size(ty):
    if ty in IT: return IT[ty][0] // 8
    if ty.startswith(('CPointer', 'CFunc')): return 8
    if ty in ('Unit', 'T'): return 1
    m = re.match(r'VArray<(\w+), ?\$(\d+)>', ty)
    if m: return size(m.group(1)) * int(m.group(2))
    f = src().fields(ty, '')
    return layout(ty, '')[1] if f and f[0] else 8
def fty(t, i):
    if t: return t
    m = re.search(r'\d([ui])(\d+)$', i or ''); return ('UInt' if m.group(1) == 'u' else 'Int') + m.group(2) if m else 'UInt64'
def layout(ty, near):
    off = 0; al = 1; out = []
    for n, t, i in src().fields(ty, near)[0]:
        t = fty(t, i); k = size(t); q = re.match(r'VArray<(\w+)', t); a = min(size(q.group(1)) if q else k, 8); off = (off + a - 1) // a * a; out.append((n, t, off)); off += k; al = max(al, a)
    return out, (off + al - 1) // al * al
def eq(a, b):
    """Equality of two values as a property."""
    if isinstance(a, tuple) or isinstance(b, tuple):
        if not (isinstance(a, tuple) and isinstance(b, tuple) and len(a) == len(b)): return False
        return simp(z3.And(*[zb(eq(x, y)) for x, y in zip(a, b)]))
    if a is None or b is None: return a is b
    if isinstance(a, P): a = a.a
    if isinstance(b, P): b = b.a
    if isinstance(a, I) and isinstance(b, I) and a.w and b.w and a.w != b.w: w = max(a.w, b.w); a, b = conv(a, w), conv(b, w)
    return binop('==', a, b)
def tr_eq(tr, exp):
    """Ordered trace equality; event names compared as CRC32 bit-vectors, arguments as bit-vectors."""
    if len(tr) != len(exp): return False
    c = []
    for (n, a, _), (m, b) in zip(tr, exp):
        if len(a) != len(b): return False
        c.append(z3.BitVecVal(zlib.crc32(n.encode()), 32) == z3.BitVecVal(zlib.crc32(m.encode()), 32))
        c += [zb(eq(x, y)) for x, y in zip(a, b) if y is not Ellipsis]
    return simp(z3.And(*c)) if c else True
def AND(*a): return simp(z3.And(*[zb(x) for x in a]))
def OR(*a): return simp(z3.Or(*[zb(x) for x in a]))
def NOT(a): return simp(z3.Not(zb(a)))
def IMP(a, b): return OR(NOT(a), b)
