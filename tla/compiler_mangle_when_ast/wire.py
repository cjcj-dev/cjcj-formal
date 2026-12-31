"""Executable byte grammar for a normalized ABI subset and its finite model."""
from collections import deque, Counter
from itertools import product
import re

from compiler_model import ALPHABET, HERE, require

NAMES = (b'a', b'ab', b'bcd')


def field(raw):
    return str(len(raw)).encode() + raw


def number(n, tree=False):
    # DecimalToManglingNumber appends low digits first. The separate tree
    # encoder fills its buffer backwards. Both reserve '_' alone for zero.
    if not 0 <= n <= 2147483647:
        return b''
    if not n:
        return b'_'
    n -= 1
    out = ''
    while True:
        n, r = divmod(n, 62)
        out += ALPHABET[r]
        if not n:
            return (out[::-1] if tree else out).encode() + b'_'


def read_number(raw, tree=False):
    require(raw.endswith(b'_'), 'unterminated ordinal')
    digits = raw[:-1].decode()
    value = 0
    for d in digits if tree else digits[::-1]:
        value = value * 62 + ALPHABET.index(d)
    return value + bool(digits)


def emit(d, n, mutant=False):
    if n not in d:
        return d+(n,), field(n)
    ref = b'Y' + number(d.index(n)+int(mutant), tree=True)
    return d, ref if len(ref) < len(field(n)) else field(n)


def decompress(tokens):
    # Decode literally from the evolving table, with no encoder dictionary.
    out, seen = [], []
    for token in tokens:
        if token.startswith(b'Y'):
            pos = read_number(token[1:], tree=True)
            require(pos < len(seen), 'forward or dangling reference')
            n = seen[pos]
            require(len(token) < len(field(n)), 'non-shrinking reference')
        else:
            m = re.fullmatch(rb'([1-9][0-9]*)([^0-9].*)',token)
            require(m and int(m[1]) == len(m[2]), 'bad literal')
            n = m[2]
            if n not in seen:
                seen.append(n)
        out.append(n)
    return tuple(out)


def small_wire(k, mutant):
    pkg,n,kind = k
    stem = pkg + field(n)
    ty = b'CN'+stem+b'E'
    fn = b'_CN'+stem+b'Hi'
    return (ty, b'CN'+stem+b'IG_E', fn+(b'' if mutant else b'#'),
            fn+b'EL_E', b'_CN'+pkg+b'X'+ty+b'Uf$K_E')[kind]


def bfs(src, mutant=''):
    depth = int(re.search(r'Depth\s*=\s*(\d+)', (HERE/'MangleWhenModel.cfg').read_text())[1])
    keys = tuple(product((b'at',b'1p'),NAMES,range(5)))
    points = tuple(product(range(2),repeat=2))
    q = deque([('root',)])
    seen = set()
    while q:
        state = q.popleft()
        if state in seen:
            continue
        seen.add(state)
        mode, *args = state
        if mode=='root':
            q.extend(('wire',a,b) for a,b in product(keys,repeat=2))
            q.append(('compress',(),(),()))
            q.extend(('when',i,*flags) for i in range(15)
                     for flags in product((False,True),repeat=4))
            q.extend(('pos',*abc) for abc in product(points,repeat=3))
            q.extend(('clone',l,r,op,()) for l,r,op in product((1,2),(1,2),('AND','OR')))
        elif mode=='wire':
            a,b = args
            require(a==b or not small_wire(b,mutant=='EOF').startswith(small_wire(a,mutant=='EOF')),
                    'EOF')
        elif mode=='compress':
            d,inputs,tokens = args
            require(decompress(tokens)==inputs and d==tuple(dict.fromkeys(inputs)), 'backref')
            if len(inputs)<depth:
                for n in NAMES:
                    new,token = emit(d,n,mutant=='backref')
                    q.append((mode,new,inputs+(n,),tokens+(token,)))
        elif mode=='when':
            i,debug,test,feature,stack = args
            row = src.rows[i]
            a,b = debug and (feature or test), stack or row['wasm32_wasi']
            dual = (not a and not b) if mutant=='DeMorgan' else (not a or not b)
            require((not (a and b))==dual and (not (a or b))==(not a and not b),'DeMorgan')
            wasi = row['wasm32_wasi'] and not (mutant=='profile' and i==13)
            require((wasi or row['wasm32_js'])==row['wasm']
                    and row['wasm32_wasi']==(row['os']=='WASI')
                    and (row['env'] not in ('android','ohos') or row['os']=='Linux')
                    and src.rows.count(row)==1, 'profile')
        elif mode=='pos':
            a,b,c = args
            def less(x,y):
                return x[0]<y[0] or (x[0]==y[0] and x[1]<y[1] and mutant!='column')
            require(less(a,b)==(not less(b,a) and a!=b)
                    and (not (less(a,b) and less(b,c)) or less(a,c)), 'column')
        else:
            l,r,op,dst = args
            nodes = (('ref',1),('lit',2),(op,l,r))
            for i,(ident,node) in enumerate(dst):
                require(ident==i+4 and node[0]==nodes[i][0] and
                        (node==nodes[i] if i<2 else node[1:]==(dst[l-1][0],dst[r-1][0])), 'alias')
            i = len(dst)
            if i<3:
                copy = nodes[i] if i<2 else (op,l+3,r if mutant=='alias' else r+3)
                q.append((mode,l,r,op,dst+((i+4,copy),)))
    counts = Counter(st[0] for st in seen)
    require(counts==dict(root=1,wire=900,when=240,pos=64,clone=32,
                         compress=sum(3**i for i in range(depth+1))), 'BFS branch coverage')
    return len(seen)


def check_bfs(src):
    n = bfs(src)
    for fault in ('EOF','DeMorgan','profile','column','alias','backref'):
        try:
            bfs(src,fault)
        except AssertionError as e:
            require(str(e)==fault or (fault=='backref' and str(e)=='forward or dangling reference'),
                    f'wrong counterexample {e}')
        else:
            raise AssertionError('surviving mutant '+fault)
    print(f'[PASS] BFS {n} states, killed EOF, back-reference, De Morgan, profile, column and clone mutants')
    return n


class Grammar:
    """Abstract keys carry ABI identities, including already assigned file IDs."""
    def __init__(self, src):
        self.std = {k.encode():v.encode() for k,v in src.std.items()}
        self.reverse = {v:k for k,v in self.std.items()}
        self.prims = [v.encode() for v in src.primitive.values()] + [b'k']

    def pkg(self,p):
        return self.std.get(p,field(p.replace(b'::',b':',1)))

    def types(self,ts):
        return b''.join(map(self.encode,ts))

    def generic(self,ts):
        return b'I'+self.types(ts) if ts else b''

    def encode(self,key):
        k,*args = key
        if k in self.prims:
            return k
        if k==b'G':
            return k+number(args[0])
        if k in (b'RN',b'CN',b'NN'):
            p,n,g = args
            return k+self.pkg(p)+field(n)+self.generic(g)+b'E'
        if k in (b'F0',b'FC'):
            return k+self.types(args)+b'E'
        if k==b'T':
            return k+number(len(args))+self.types(args)+b'E'
        if k==b'X':
            p,t,f,i = args
            return b'_CN'+self.pkg(p)+k+self.encode(t)+b'U'+f+b'K'+number(i)+b'E'
        p,n,g,params,idx = args
        fn = b'_CN'+self.pkg(p)+field(n)+self.generic(g)+b'H'+(self.types(params) or b'v')
        return fn if k==b'H' else fn+b'EL'+number(idx)+b'E'


class Reader:
    """Inverse grammar. Recover field lengths and list ends from the wire alone."""
    def __init__(self,g,buf):
        self.g,self.buf,self.i = g,buf,0

    def take(self,token):
        if self.buf.startswith(token,self.i):
            self.i += len(token)
            return True
        return False

    def expect(self,t):
        require(self.take(t), f'expected {t} at {self.i} in {self.buf}')

    def name(self):
        start = self.i
        while self.buf[self.i:self.i+1].isdigit():
            self.i += 1
        require(self.i>start and self.buf[start]!=48, 'empty or noncanonical length')
        pos = self.i
        self.i += int(self.buf[start:pos])
        require(self.i<=len(self.buf), 'truncated name')
        return self.buf[pos:self.i]

    def pkg(self):
        code = self.buf[self.i:self.i+2]
        if code in self.g.reverse:
            self.i += 2
            return self.g.reverse[code]
        return self.name().replace(b':',b'::',1)

    def ordinal(self):
        pos = self.i
        self.i = self.buf.index(b'_',pos)+1
        return read_number(self.buf[pos:self.i])

    def many(self,stop):
        items = []
        while self.i<len(self.buf) and self.buf[self.i:self.i+1]!=stop:
            items.append(self.ty())
        return tuple(items)

    def generic(self,stop):
        return self.many(stop) if self.take(b'I') else ()

    def ty(self):
        for t in self.g.prims:
            if self.take(t):
                return (t,)
        if self.take(b'G'):
            return b'G',self.ordinal()
        tag = self.buf[self.i:self.i+2]
        if self.take(b'T'):
            arity = self.ordinal()
            key = (b'T',)+tuple(self.ty() for _ in range(arity))
        elif tag in (b'CN',b'NN',b'RN'):
            self.i += 2
            key = tag,self.pkg(),self.name(),self.generic(b'E')
        else:
            require(tag in (b'F0',b'FC'), 'unknown type')
            self.i += 2
            key = (tag,)+self.many(b'E')
        self.expect(b'E')
        return key

    def parse(self):
        if not self.take(b'_CN'):
            result = self.ty()
        else:
            p = self.pkg()
            if self.take(b'X'):
                t = self.ty()
                self.expect(b'U')
                start = self.i
                while self.i<start+13:
                    if self.take(b'$'):
                        break
                    self.i += 1
                f = self.buf[start:self.i]
                self.expect(b'K')
                result = b'X',p,t,f,self.ordinal()
                self.expect(b'E')
            else:
                n,g = self.name(), self.generic(b'H')
                self.expect(b'H')
                params = () if self.take(b'v') else self.many(b'E')
                if self.take(b'EL'):
                    result = b'L',p,n,g,params,self.ordinal()
                    self.expect(b'E')
                else:
                    result = b'H',p,n,g,params,None
        require(self.i==len(self.buf),'trailing bytes')
        return result


def check_grammar(src):
    g = Grammar(src)
    names = NAMES + (b'X1',b'a'*9,b'a'*10,b'a'*100,'盒'.encode())
    pkgs = (b'p',b'p.q',b'org::p.q',b'org::std.core',*g.std)
    base = [(p,) for p in g.prims]+[(b'G',i) for i in (0,1,62,63,3845)]
    types = base + [(tag,p,n,gs) for tag,p,n,gs in product(
        (b'RN',b'CN',b'NN'),pkgs,names,((),((b'G',0),),((b'i',),(b'l',))))]
    sample = [base[0],(b'i',),(b'Dh',),(b'G',0),types[-1],types[30]]
    nested = [(tag,a,b) for tag,a,b in product((b'T',b'F0',b'FC'),sample,sample)]
    types += nested + [(b'CN',b'std.core',b'Box',(t,)) for t in nested]
    symbols = set()
    def check(key):
        raw = g.encode(key)
        require(raw not in symbols and Reader(g,raw).parse()==key, f'collision/parse failure {key}')
        symbols.add(raw)
    for t in types:
        check(t)
    ordered = sorted(symbols)
    require(all(not b.startswith(a) for a,b in zip(ordered, ordered[1:])), 'type prefix')
    for p,t,f,i in product(pkgs,sample,(b'm$', b'a'*12+b'$', b'0123a456789BC'),(0,1,62,63)):
        check((b'X',p,t,f,i))
    for p,n,gs,params in product(pkgs,names,((),((b'G',0),)),
                                 ((),((b'i',),),((b'i',),(b'l',)),(nested[0],types[-1]))):
        check((b'H',p,n,gs,params,None))
        for idx in (0,63):
            check((b'L',p,n,gs,params,idx))
    # The digit-start exclusion is essential even for two concatenated fields.
    require(field(b'2')+field(b'a'*10)==field(b'10'+b'a'*10), 'digit-leading control')
    short = g.encode((b'H',b'p',b'a',(),((b'i',),),None))
    long = g.encode((b'H',b'p',b'a',(),((b'i',),(b'l',)),None))
    require(short!=long and long.startswith(short), 'EOF witness')
    d,tokens = (),[]
    for i in range(80):
        d,tok = emit(d,b'LongName'+str(i).encode())
        tokens.append(tok)
    tokens += [emit(d, n)[1] for n in reversed(d)]
    require(decompress(tokens)==d+d[::-1] and tokens[-64]==b'Y10_', 'multi-digit backrefs')
    for i in (*range(4000),238328,238329,916132833,2147483647):
        for tree in (True,False):
            require(read_number(number(i,tree),tree)==i,'ordinal inverse')
    print(f'[PASS] {len(symbols)} distinct ABI keys round-trip with model decoder, '
          f'{len(types)} prefix-free types, 80 reference slots')
