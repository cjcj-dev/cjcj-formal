"""Read cjcj CR01 FlatBuffers. Field indices follow schema/StdxChirFormat.fbs.
References use package-wide 1-based IDs, never the ambiguous display names.
"""
import struct
from dataclasses import dataclass
from pathlib import Path

OPS = """Invalid Goto Branch MultiBranch Exit TryApply TryInvoke TryIntrinsic
RaiseException TrySpawn TryNumericCast TryAllocate TryRawArrayAllocate TryNeg
TryAdd TrySub TryMul TryDiv TryMod TryExp TryLShift TryRShift Neg Not BitNot
Add Sub Mul Div Mod Exp LShift RShift BitAnd BitOr BitXor LT GT LE GE Equal
NotEqual And Or StaticCast Box UnboxToValue UnboxToRef NumericCast CastToConcrete
CastToGeneric Allocate Load Store GetElementByName GetElementRef StoreElementByName
StoreElementRef Field FieldByName RawArrayAllocate RawArrayLiteralInit
RawArrayInitByValue VArrayExpr VArrayBuilder Constant Debug Tuple InstanceOf
GetException Spawn Lambda GetInstantiateValue Apply Invoke Intrinsic GetRtti
GetRttiStatic Exclave StartRegion EndRegion InlineAsm""".split()
TYPES = """Invalid Int8 Int16 Int32 Int64 IntNative UInt8 UInt16 UInt32 UInt64
UIntNative Float16 Float32 Float64 Rune Bool Unit Nothing Void Tuple Struct Enum
Func Class RawArray VArray CPointer CString Generic Ref Box This""".split()


class Table:
    def __init__(self, data, address=0):
        self.data = data
        self.p = self.offset(0) if not address else address
        self.vt = self.p - self.read(self.p, 'i')
        self.size = self.read(self.vt, 'H')

    def read(self, p, fmt='I'):
        return struct.unpack_from('<' + fmt, self.data, p)[0]

    def offset(self, p):
        return p + self.read(p)

    def field(self, i):
        d = 4 + i * 2
        return self.read(self.vt + d, 'H') if d < self.size else 0

    def num(self, i, fmt='I', default=0):
        d = self.field(i)
        return self.read(self.p + d, fmt) if d else default

    def ptr(self, i):
        d = self.field(i)
        if not d:
            raise ValueError(f'missing table field {i} at {self.p}')
        return self.offset(self.p + d)

    def sub(self, i=0):
        return Table(self.data, self.ptr(i))

    def string(self, i):
        if not self.field(i):
            return ''
        p = self.ptr(i)
        return self.data[p+4:p+4+self.read(p)].decode()

    def vec(self, i, fmt='I'):
        if not self.field(i):
            return ()
        p = self.ptr(i)
        return struct.unpack_from(f'<{self.read(p)}{fmt}', self.data, p+4)

    def tables(self, i):
        if not self.field(i):
            return []
        p = self.ptr(i)
        return [Table(self.data, self.offset(p+4+j*4)) for j in range(self.read(p))]


@dataclass
class Ins:
    eid: int
    op: str
    out: int
    ty: str
    args: tuple
    mode: int
    extra: object
    annotations: dict
    loc: str


@dataclass
class Function:
    name: str
    signature: tuple
    params: tuple
    entry: int
    ret: int
    blocks: dict
    types: dict

    def instructions(self):
        for block in self.blocks.values():
            yield from block


class Package:
    def __init__(self, path):
        data = Path(path).read_bytes()
        if data[4:8] != b'CR01':
            raise ValueError('expected CR01 CHIR')
        self.root = r = Table(data)
        self.phase = r.num(12, 'B')
        self.name = r.string(0)
        self.types, self.values, self.exprs, self.defs = [
            dict(enumerate(zip(r.vec(i, 'B'), r.tables(i+1), strict=True), 1))
            for i in (3, 5, 7, 9)]
        self.names = {k: t.sub().sub().string(2) for k, (tag, t) in self.values.items()
                      if tag == 11}
        self.bodies = {s: k for k, s in self.names.items() if self.values[k][1].num(8)}
        self.enums = {d.sub().string(4): tuple(c.string(0) for c in d.tables(1))
                      for tag, d in self.defs.values() if tag == 1}

    def type_parts(self, i):
        tag, row = self.types[i]
        b = row if tag == 1 else row.sub()
        name = TYPES[b.num(0, 'B')]
        if tag == 5:
            name = self.defs[row.num(1)][1].sub().string(4)
        return name, b.vec(1)

    def typename(self, i):
        if not i:
            return ''
        name, args = self.type_parts(i)
        return name + ('<' + ','.join(map(self.typename, args)) + '>' if args else '')

    def instruction(self, eid, owner):
        tag, row = self.exprs[eid]
        e = row if tag == 1 else row.sub()
        if tag in (3, 14, 15):
            e = e.sub()
        if e.num(4) != owner or (e.vec(3) and tag != 16):
            raise ValueError('wrong owner or nested block group')
        op, args = OPS[e.num(1, 'B')], e.vec(2)
        extra = None
        mode = row.num(1, 'B') if tag in (4, 18, 23) else 0
        if op == 'Constant':
            kind, val = self.values[args[0]]
            extra = None if kind in (6, 7) else val.num(1, {1: 'B', 4: 'Q'}[kind])
        elif op in ('Field', 'MultiBranch', 'GetElementRef', 'StoreElementRef'):
            extra = row.vec(1, 'Q')
        elif op == 'Apply':
            extra = self.names.get(args[0])
        elif op == 'Lambda':
            if e.vec(3) != (row.num(7),):
                raise ValueError('inconsistent lambda body')
            extra = self.body(f'lambda.{eid}', row.num(1), row.vec(5), row.num(7), row.num(8))
        elif op == 'InstanceOf':
            extra = self.typename(row.num(1))
        elif op == 'Intrinsic':
            extra = row.num(1, 'H')
        base = e.sub()
        annotations = {a: t.num(0, 'B', int(a in (1, 2)))
                       for a, t in zip(base.vec(0, 'B'), base.tables(1), strict=True) if a in (1, 2, 9)}
        loc = base.sub(2)
        pos = loc.sub(2)
        source = f'{Path(loc.string(0)).name}:{pos.num(0)}:{pos.num(1)}'
        return Ins(eid, op, e.num(5), self.typename(e.num(6)), args, mode, extra,
                   annotations, source)

    def function(self, symbol):
        f = self.values[self.bodies[symbol]][1]
        return self.body(symbol, f.sub().sub().num(1), f.vec(9), f.num(8), f.num(10))

    def body(self, symbol, ty, params, group_id, ret):
        sig, ts = self.type_parts(ty)
        if sig != 'Func' or len(ts) != len(params)+1:
            raise ValueError('invalid signature')
        signature = tuple(map(self.typename, ts))
        group = self.values[group_id][1]
        blocks = {b: [self.instruction(e, b) for e in self.values[b][1].vec(2)]
                  for b in group.vec(2)}
        types = dict(zip(params, signature[:-1], strict=True))
        for block in blocks.values():
            for ins in block:
                if ins.out:
                    if ins.out in types:
                        raise ValueError('multiple SSA definitions')
                    types[ins.out] = ins.ty
        return Function(symbol, signature, params, group.num(1), ret, blocks, types)
