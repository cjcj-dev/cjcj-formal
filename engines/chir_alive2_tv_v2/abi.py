"""Relate abstract CHIR arguments to x86-64 LLVM parameters and byte images."""
from dataclasses import dataclass
import z3 as z
from llvm_ir import OPTION, PTR, Pointer, Layout, scalar, record, width, parts, parse, require, niche

PREFIX = '@_CN6corpus'


@dataclass
class Variant:
    tag: object
    # One typed payload per constructor, sharing the same storage.
    cases: dict


class Types:
    def __init__(self, pkg):
        self.fields, self.cases, self.names = {}, {}, {}
        for kind, row in pkg.defs.values():
            d = row.sub()
            t = d.string(4)
            if not (t.startswith(PREFIX) or t == OPTION):
                continue
            self.names[t] = d.string(3)
            if kind == 1:
                require(not row.num(2, 'B'), t)
                self.cases[t] = [(c.string(0), tuple(pkg.typename(k) for k in
                                   pkg.type_parts(c.num(2))[1][:-1])) for c in row.tables(1)]
            else:
                require(kind in (2, 3), t)
                if kind == 2:
                    require(not row.num(3, 'B') and not row.num(2, 'q'), t)
                self.fields[t] = (kind, [(m.string(0), pkg.typename(m.num(2))) for m in d.tables(10)])
        require(self.cases[OPTION] == [('Some', ('Generic',)), ('None', ())], 'Option ABI')

    def layout(self, t, ll, layouts):
        def child(ty):
            return self.layout(ty, ll, layouts)
        if t.startswith('Ref<'):
            target = t[4:-1]
            require(self.fields[target.split('<')[0]][0] == 3, t)
            data = child(target)
            return Layout(8 + data.size, 8, tuple((8+k, v) for k,v in data.fields))
        head, _, tail = t.partition('<')
        arg = tail[:-1]
        if head == 'Tuple':
            expected = record(map(child, parts(arg)))
            name = t
        elif head == OPTION:
            expected = record([scalar(1), child(arg)])
            name = 'enum.std.core:Option<' + arg + '>'
        elif t in self.cases:
            size = max(sum(child(x).size for x in case) for _, case in self.cases[t])
            if not size:
                return scalar(32)
            expected = record([Layout(4 + size, 1)])
            name = 'enum.corpus:' + self.names[t]
        elif head in self.fields:
            kind, fields = self.fields[head]
            expected = record(child(arg if x == 'Generic' else x) for _, x in fields)
            name = ('record' if kind == 2 else 'ObjLayout') + '.corpus:' + self.names[head]
            if arg:
                name += '<' + arg + '>'
        else:
            return scalar(width(t))
        actual = ll.layout('%"' + name + '"')
        require(actual == expected, (t, actual, expected))
        layouts[name] = expected.describe()
        return expected


class Inputs:
    def __init__(self, types, sig, ll, fn):
        self.domain, self.layouts = [], {}
        self.images, self.bases, self.cargs, self.largs = {}, {}, [], {}
        result, params, _ = fn
        require(result == 'i'+str(width(sig[-1])), (result, sig))
        for i, (t, param) in enumerate(zip(sig[:-1], params, strict=True)):
            ty, name = parse(r'(ptr addrspace\(1\)|ptr|i\d+)(?: [^%]+)? (%[\w.]+)', param)
            key = f'arg{i}'
            if niche(t):
                require(ty == PTR, param)
                tag, address = z.BitVec(key+'.none', 1), z.BitVec(key+'.ref', 64)
                self.domain.append(address != 0)
                src = Variant(tag, {})
                dst = z.If(tag == 1, z.BitVecVal(0, 64), address)
            else:
                layout = types.layout(t, ll, self.layouts)
                if layout.bits:
                    require(ty == 'i'+str(layout.bits), param)
                    src = dst = z.BitVec(key, layout.bits)
                    if t in types.cases:
                        self.domain.append(z.ULT(src, len(types.cases[t])))
                else:
                    require(ty == (PTR if t.startswith('Ref<') else 'ptr'), param)
                    self.images[i] = raw = z.BitVec(key+'.image', layout.size*8)
                    self.bases[i] = base = z.BitVec(key+'.base', 64)
                    self.domain.extend([base != 0, base & (layout.align-1) == 0,
                                        z.ULE(base, (1 << 64)-1-layout.size)])
                    dst = Pointer(i)
                    def decode(node, offset):
                        if node.bits:
                            return self.read(Pointer(i, offset), node.bits)
                        return tuple(decode(v, offset+k) for k,v in node.fields)
                    if t in types.cases:
                        tag = self.read(dst, 32)
                        self.domain.append(z.ULT(tag, len(types.cases[t])))
                        payloads = {}
                        for k, (_, fields) in enumerate(types.cases[t]):
                            if fields:
                                field, = fields
                                require(field not in payloads, 'ambiguous payload type')
                                payloads[field] = (k, self.read(Pointer(i, 4), width(field)))
                        src = Variant(tag, payloads)
                    elif t.startswith(OPTION+'<'):
                        self.domain.append(z.ULE(z.Extract(7, 0, raw), 1))
                        tag, value = decode(layout, 0)
                        src = Variant(tag, {t[len(OPTION)+1:-1]: (0, value)})
                    else:
                        src = decode(layout, 0)
            self.cargs.append(src)
            self.largs[name] = dst

    def read(self, p, w):
        return z.Extract(8*p.offset+w-1, 8*p.offset, self.images[p.arg])
