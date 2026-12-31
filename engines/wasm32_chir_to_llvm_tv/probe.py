"""A bounded, non-reentrant HashMap<Int64,Int32>.contains specialization."""
import z3 as z
from contracts import MAP
from llvm_ir import Pointer, record, scalar, require, literal


class Probe:
    capacity = 8
    array_type = '%"ArrayLayout.std.collection:HashMapSlot<Int64,Int32>"'
    slot_type = '%"record.std.collection:HashMapSlot<Int64,Int32>"'

    def __init__(self, pkg, sig, module, fn):
        require(sig == (MAP, 'Int64', 'Bool'), sig)
        require(fn[:2] == ('i1', ['ptr addrspace(1) %this', 'i64 noundef %key', 'ptr %outerTI']), fn[:2])
        members = {d.sub().string(4): [m.string(0) for m in d.sub().tables(10)]
                   for kind, d in pkg.defs.values() if kind in (2, 3)}
        require(members['@_CNac7HashMapIG_G0_E'] == ['count','threshold','shift','modCount','slots']
                and members['@_CNat5ArrayIG_E'] == ['rawptr','start','len']
                and members['@_CNac11HashMapSlotIG_G0_E'] == ['hash','key','value'], 'CHIR map fields')
        array = record(map(scalar, (32,64,64)))
        expected = {
            '%"record.std.core:Array<T>"': array,
            '%"ObjLayout.std.collection:HashMap<K,V>"': record([scalar(64)]*4+[array]),
            self.slot_type: record(map(scalar, (64,64,32))),
            '%ArrayBase': record([scalar(64)])
        }
        self.layouts = {}
        for ty, layout in expected.items():
            require(module.layout(ty) == layout, ty)
            self.layouts[ty] = layout.describe()
        require(module.types[self.array_type] == '{ %ArrayBase, [0 x '+self.slot_type+'] }', self.array_type)
        self.stride = module.layout(self.slot_type).size
        self.payload_offset = module.layout('%ArrayBase').size
        self.array_bytes = 8 + self.payload_offset + self.capacity*self.stride
        base, self.array = z.BitVecs('map.base array.base', 32)
        self.bases = {0:base, 'array':self.array}
        self.domain = [base != 0, base & 7 == 0, self.array != 0, self.array & 7 == 0,
                       z.ULE(base, 2**32-64), z.ULE(self.array, 2**32-self.array_bytes),
                       z.Or(z.ULT(base+63, self.array), z.ULT(self.array+self.array_bytes-1, base))]
        # At most one occupied slot at an arbitrary bucket. No predicate ties
        # its stored hash to its key, so collisions and stale hashes are included.
        self.bucket = z.BitVec('bucket', 3)
        self.hash, self.key, key = z.BitVecs('stored.hash stored.key query.key', 64)
        self.value = z.BitVec('stored.value', 32)
        count = z.If(self.hash == 0, literal(0,64), literal(1,64))
        threshold, mod = z.BitVecs('threshold version', 64)
        zero, length, shift = (literal(i,64) for i in (0, self.capacity, 61))
        self.cargs = [(count, threshold, shift, mod, (self.array, zero, length)), key]
        self.largs = {'%this':Pointer(0), '%key':key}
        self.images = {0:z.Concat(length, zero, z.BitVec('array.pad',32), self.array,
                                  mod, shift, threshold, count, z.BitVec('header',64))}

    def witness(self):
        # Require a real entry in its home bucket, looked up by its own key.
        mixed = ((self.key ^ z.LShR(self.key, 32)) * 11400714819323198485) | 1
        return (self.key == self.cargs[1], self.hash == mixed, self.bucket == z.Extract(63,61,mixed))

    def read(self, ptr, w):
        return z.simplify(z.Extract(ptr.offset*8+w-1, ptr.offset*8, self.images[ptr.arg]))

    def slot(self, index):
        hit = index == z.ZeroExt(61, self.bucket)
        return (z.If(hit, self.hash, literal(0,64)), self.key, self.value)

    def read_slot(self, ptr, w, trace, pc):
        # Retain the emitted i32 index through the field GEP. Verify the
        # physical displacement in bytes before selecting a logical slot.
        # The independent ABI includes both object and array headers.
        i = ptr.slot_index
        require(i is not None, 'missing slot GEP')
        trace.fail_if(pc, z.UGT(ptr.offset, self.array_bytes-(w+7)//8), 'array bounds')
        displacement = ptr.offset - (16 + 24*i)
        occupied = i == z.ZeroExt(29, self.bucket)
        fields = ((0, z.If(occupied, self.hash, literal(0,64))),
                  (8, self.key), (16, self.value))
        valid, result = [], literal(0,w)
        for offset, bits in fields:
            if w == bits.size():
                valid.append(displacement == offset)
                result = z.If(displacement == offset, bits, result)
        trace.fail_if(pc, z.Not(z.Or(*valid)), 'invalid slot field')
        return z.simplify(result)
