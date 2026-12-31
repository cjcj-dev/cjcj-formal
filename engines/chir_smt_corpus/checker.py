"""Path-sensitive interpreter of the cjcj raw CHIR subset used by the corpus."""
from collections import defaultdict
from dataclasses import dataclass
import operator
import re
import z3 as z
from extract import digest
from corpus import BASE

BINARY = {'Add': operator.add, 'Sub': operator.sub, 'Mul': operator.mul,
          'BitAnd': operator.and_, 'BitOr': operator.or_, 'BitXor': operator.xor,
          'Equal': operator.eq, 'NotEqual': operator.ne}
CMP = {'LT': (operator.lt,z.ULT), 'LE': (operator.le,z.ULE),
       'GT': (operator.gt,z.UGT), 'GE': (operator.ge,z.UGE)}
CALLS = {'@_CNat5ArrayIG_EixHl':'index', '@_CNat5ArrayIG_E12getUncheckedHl':'index',
         '@_CNatXRNat5ArrayIG_E4sizepgHv':'size', '@_CNat6OptionIG_E10getOrThrowHv':'unwrap',
         '@_CNat6OptionIG_E6isNoneHv':'none', '@_CNat6OptionIG_E6isSomeHv':'some'}
OPS = set(BINARY) | set(CMP) | set('Debug Allocate Load Store Constant NumericCast ClassStaticCast '
    'LShift RShift Div Mod BitNot Neg Not Tuple Field FieldByName GetElementByName Apply'.split())
TOKENS = {'Add':'+','Sub':'-','Mul':'*','Neg':'-', 'LShift':'<<','RShift':'>>','Div':'/','Mod':'%'}
ARRAY = '@_CNat5ArrayIG_E<'
OPTION = '@_CNat6OptionIG_E<Int64>'


def width(typ):
    bits, = re.fullmatch(r'U?Int(8|16|32|64|Native)',typ).groups()
    return 64 if bits == 'Native' else int(bits)


def signed(typ):
    return typ.startswith('Int')


def cast(x, bits, sign):
    diff = bits - x.size()
    if diff == 0:
        return x
    if diff < 0:
        return z.Extract(bits-1,0,x)
    return (z.SignExt if sign else z.ZeroExt)(diff,x)


def value(m,x,sign=False):
    y = m.eval(x,model_completion=True)
    if z.is_bool(y):
        return z.is_true(y)
    return y.as_signed_long() if sign else y.as_long()


def split_types(s):
    depth = 0
    start = 0
    for i,c in enumerate(s):
        if c == '<':
            depth += 1
        elif c == '>':
            depth -= 1
        elif c == ',' and depth == 0:
            yield s[start:i].strip()
            start = i+1
    if s:
        yield s[start:].strip()


@dataclass(frozen=True)
class Ins:
    dst: str
    typ: str
    op: str
    args: tuple
    detail: str
    raw: str
    block: int

    def check(self, wrapping):
        if self.op in ('Div','Mod'):
            return 'division_by_zero'
        if self.op in ('LShift','RShift'):
            return 'shift_range'
        if self.op == 'Apply':
            return {'index':'bounds','unwrap':'unwrap'}.get(CALLS[self.detail])
        if not wrapping and self.op in ('Add','Sub','Mul','Neg'):
            return 'wrap'


def parse_op(line,b):
    dst,typ,op,detail,tail = re.fullmatch(r'(%\d+): (.+?) = (\w+)([^ ]*)(?: (.*))?',line).groups()
    args = tuple(tail.split(', ')) if tail else ()
    if op not in OPS:
        raise ValueError(line)
    if op == 'Apply':
        detail,*args = args
        if detail not in CALLS:
            raise ValueError(line)
    return Ins(dst,typ,op,tuple(args),detail,line,b)


class Function:
    def __init__(self, module, name, symbol, src):
        self.module, self.name, self.symbol = module,name,symbol
        self.file,self.body,self.wrapping = src
        self.text = module.defs[symbol]
        lines = self.text.splitlines()
        params = re.fullmatch(r'func @\S+: \((.*?)\) -> .* \{',lines[0])[1]
        ids,entry = re.fullmatch(r'  group 0\((.*?)\) entry #(\d+)',lines[1]).groups()
        self.entry = int(entry)
        self.params = dict(zip(re.findall(r'%\d+',ids),split_types(params),strict=True))
        self.types = self.params.copy()
        self.blocks, self.terms, self.arms, self.checks = {},{},{},{}
        self.names = {}
        b = None
        for line in lines[2:-1]:
            line = line.strip()
            if match := re.fullmatch(r'block #(\d+):',line):
                b = int(match[1])
                if b in self.blocks:
                    raise ValueError(line)
                self.blocks[b] = []
                continue
            if b is None or b in self.terms:
                raise ValueError(line)
            if line.startswith('%'):
                ins = parse_op(line,b)
                if ins.dst in self.types:
                    raise ValueError(line)
                self.types[ins.dst] = ins.typ
                if ins.op == 'Debug':
                    self.names[ins.args[0]] = ins.args[1]
                self.blocks[b].append(ins)
                if check := ins.check(self.wrapping):
                    self.checks[ins.dst] = (ins,check)
                continue
            edges = []
            cond = None
            if match := re.fullmatch(r'Branch (%\d+) -> #(\d+), #(\d+)',line):
                cond = match[1]
                edges = [('true',int(match[2])),('false',int(match[3]))]
            elif match := re.fullmatch(r'MultiBranch (%\d+) -> #(\d+)((?:, \d+: #\d+)+)',line):
                cond = match[1]
                edges = [('default',int(match[2]))] + [
                    (k,int(t)) for k,t in re.findall(r', (\d+): #(\d+)',match[3])]
            elif match := re.fullmatch(r'GoTo -> #(\d+)',line):
                edges = [(None,int(match[1]))]
            elif line != 'Exit':
                raise ValueError(line)
            self.terms[b] = cond,edges
            if cond:
                for label,target in edges:
                    key = f'#{b}/{label}'
                    if key in self.arms:
                        raise ValueError(line)
                    self.arms[key] = dict(id=key,instruction=line,target=target)
        if self.blocks.keys() != self.terms.keys() or self.entry not in self.blocks:
            raise ValueError(symbol)
        for cond,edges in self.terms.values():
            if any(t not in self.blocks for _,t in edges):
                raise ValueError(symbol)

    def location(self,ins):
        # Text dumps have no line table. For reported sites require a source
        # operator with an unambiguous ordinal in the original declaration.
        token = TOKENS.get(ins.op)
        if ins.op == 'Apply':
            token = ('getUnchecked(' if 'getUnchecked' in ins.detail else
                     'getOrThrow(' if 'getOrThrow' in ins.detail else '[')
        lines = []
        for lineno,code in self.body.items():
            if token:
                code = code.replace('->','')
                lines.extend([lineno]*code.count(token))
        same = sorted([int(i.dst[1:]) for ops in self.blocks.values() for i in ops
                       if i.op == ins.op and i.detail == ins.detail])
        if len(lines) == len(same):
            return f'{self.file}:{lines[same.index(int(ins.dst[1:]))]}'
        if len(set(lines)) == 1:
            return f'{self.file}:{lines[0]}'
        return None


@dataclass
class Trace:
    pc: object
    blocks: tuple
    arms: tuple
    operands: tuple = ()


class Engine:
    def __init__(self, f):
        self.f = f
        self.inputs = {}
        self.domain = []
        self.assumptions = []
        self.reached = defaultdict(list)
        self.sites = defaultdict(list)
        self.cuts = []
        self.bound = 3 if f.name == 'stealStride' else 66
        self.init = {k:self.parameter(f.names[k],t) for k,t in f.params.items()}
        self.solver = z.SolverFor('QF_ABV')
        self.solver.set(timeout=15000)
        self.solver.add(*self.domain)
        self.cache = {}

    def scalar(self,name,t):
        x = z.Bool(name) if t == 'Bool' else z.BitVec(name,width(t))
        self.inputs[name] = (x,signed(t))
        return x

    def array(self,name,elem):
        length = self.scalar(name+'.size','Int64')
        self.domain.append(length >= 0)
        return (length,z.Array(name,z.BitVecSort(64),z.BitVecSort(width(elem))))

    def parameter(self,name,t):
        if t.startswith(ARRAY):
            return self.array(name,t[len(ARRAY):-1])
        if t == OPTION:
            return self.scalar(name+'.some','Bool'),self.scalar(name+'.value','Int64')
        if t in self.f.module.enums:
            tag = self.scalar(name,'UInt32')
            cases = self.f.module.enums[t]
            if not cases:
                raise ValueError(t)
            self.domain.append(z.ULT(tag,len(cases)))
            self.assumptions.append(f'{name} is a CHIR enum tag in 0..{len(cases)-1}')
            return tag
        if t == '@_CNat5RangeIG_E<Int64>':
            fields = {k:self.scalar(name+'.'+k, 'Bool' if k == 'isClosed' else 'Int64')
                      for k in ('step','start','end','isClosed')}
            self.domain.append(fields['step'] != 0)
            self.assumptions.append('Range.init requires step != 0')
            return fields
        if t.startswith('Ref<@_CNac12HashMapTable') and self.f.name == 'position':
            size = self.scalar('this.size','Int64')
            buckets = self.array('this.buckets','UInt32')
            self.domain.extend([size >= 8, size < 1<<62, size & (size-1) == 0,
                                buckets[0] == z.If(size <= 1<<24,size,size*2)])
            self.assumptions.append('HashMapTable capacity is a power of two in [8, 2^62), with one word per bucket through 2^24 and two thereafter')
            return dict(size=size,buckets=buckets)
        if t == 'Ref<@_CN9cjcj:sema15TypeCheckerImplE>' and self.f.name == 'PrimitiveLayoutSize':
            return {}  # unused receiver
        return self.scalar(name,t)

    def solve(self,pc):
        key = pc.get_id()
        if key in self.cache:
            return self.cache[key][1]
        self.solver.push()
        self.solver.add(pc)
        # A small concrete slice can supply SAT witnesses cheaply for nested
        # symbolic remainders. Never infer UNSAT from this extra constraint.
        if self.f.name == 'stealStride':
            for n in (3,4,6,2,1):
                self.solver.push()
                self.solver.add(self.inputs['n'][0] == n,z.ULT(self.inputs['seed'][0],8))
                witness = self.solver.model() if self.solver.check() == z.sat else None
                self.solver.pop()
                if witness is not None:
                    self.solver.pop()
                    self.cache[key] = (pc,witness)
                    return witness
        status = self.solver.check()
        if status == z.unknown:
            raise RuntimeError(f'{self.f.name}: {self.solver.reason_unknown()}')
        model = self.solver.model() if status == z.sat else None
        self.solver.pop()
        self.cache[key] = (pc,model)
        return model

    def operation(self,i,env,mem):
        op,t,a = i.op,i.typ,i.args
        if op == 'Debug':
            return None,None
        if op == 'Allocate':
            mem.pop(i.dst,None)
            return i.dst,None
        if op == 'Store':
            mem[env[a[1]]] = env[a[0]]
            return None,None
        if op == 'Load':
            if a[0].startswith('@'):
                return z.BitVecVal(self.f.module.constant(a[0]),width(t)),None
            return mem[env[a[0]]],None
        if op == 'Constant':
            if t == 'Bool' and a[0] in ('true','false'):
                return z.BoolVal(a[0] == 'true'),None
            return z.BitVecVal(int(a[0]),width(t)),None
        args = tuple(env[k] for k in a)
        x = args[0]
        if op == 'Tuple':
            return args,None
        if op == 'Field':
            return x[int(i.detail[1:-1])],None
        if op == 'FieldByName':
            return x[i.detail[1:]],None
        if op == 'GetElementByName':
            mem[i.dst] = x[i.detail[1:]]
            return i.dst,None
        if op == 'Apply':
            which = CALLS[i.detail]
            if which == 'size' or which == 'some':
                return x[0],None
            if which == 'none':
                return z.Not(x[0]),None
            if which == 'unwrap':
                return x[1],(z.Not(x[0]),(x[0],))
            if which == 'index':
                idx = args[1]
                return z.Select(x[1],idx),(z.UGE(idx,x[0]),(idx,x[0]))
            raise ValueError(i)
        sign = signed(self.f.types[a[0]])
        if op in ('NumericCast','ClassStaticCast'):
            return cast(x,width(t),sign),None
        if op == 'BitNot':
            return ~x,None
        if op == 'Not':
            return z.Not(x),None
        if op == 'Neg':
            return -x,None if self.f.wrapping else (x == (1 << (x.size()-1)) if sign else x != 0,args)
        y = args[1]
        if op in CMP:
            return CMP[op][0 if sign else 1](x,y),None
        if op in ('LShift','RShift'):
            # Compare the original full-width count, including signed negatives.
            k = cast(y,x.size(),False)
            r = x << k if op == 'LShift' else (x >> k if sign else z.LShR(x,k))
            return r,(z.UGE(y,x.size()),args)
        if op in ('Div','Mod'):
            fn = (operator.truediv if sign else z.UDiv) if op == 'Div' else (z.SRem if sign else z.URem)
            return fn(x,y),(y == 0,args)
        fn = BINARY[op]
        r = fn(x,y)
        if i.check(self.f.wrapping) == 'wrap':
            if op == 'Add' and sign:
                bad = z.And((x < 0) == (y < 0), (r < 0) != (x < 0))
                # Bit-blast can discharge e.g. sums of widened single bits
                # without enumerating all populations of a 64-bit word.
                if z.is_false(z.Then('simplify','bit-blast','simplify')(bad).as_expr()):
                    bad = z.BoolVal(False)
                return r,(bad,args)
            n = x.size()*2
            extended = fn(cast(x,n,sign),cast(y,n,sign))
            return r,(extended != cast(r,n,sign),args)
        return r,None

    def explore(self):
        todo = [(self.f.entry,self.init,{},Trace(z.BoolVal(True),(),()))]
        while todo:
            b,env,mem,prev = todo.pop()
            if prev.blocks.count(b) >= self.bound:
                if self.solve(prev.pc) is not None:
                    self.cuts.append(prev)
                continue
            blocks,arms,pc = prev.blocks+(b,),prev.arms,prev.pc
            for i in self.f.blocks[b]:
                x,hazard = self.operation(i,env,mem)
                env[i.dst] = z.simplify(x) if z.is_expr(x) else x
                if hazard is not None:
                    bad,ops = hazard
                    bad = z.simplify(bad)
                    self.sites[i.dst].append(Trace(z.And(pc,bad),blocks,arms,ops))
                    if not z.is_false(bad):
                        pc = z.simplify(z.And(pc,z.Not(bad)))
                        if z.is_false(pc):
                            break
            else:
                cond,edges = self.f.terms[b]
                for label,target in edges:
                    path,history = pc,arms
                    if cond:
                        c = env[cond]
                        if label in ('true','false'):
                            guard = c if label == 'true' else z.Not(c)
                        elif label == 'default':
                            guard = z.And(*(c != int(v) for v,_ in edges[1:]))
                        else:
                            guard = c == int(label)
                        key = f'#{b}/{label}'
                        history += (key,)
                        path = z.simplify(z.And(pc,guard))
                        self.reached[key].append(Trace(path,blocks,history))
                    if not z.is_false(path):
                        todo.append((target,env.copy(),mem.copy(),Trace(path,blocks,history)))
