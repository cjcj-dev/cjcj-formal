"""A small typed expression AST and structural slices of Cangjie and C++.

A node is [operation, type, ...children or literal]. ref denotes an opaque
value. An external call is an input at its evaluation site, never executed.
"""
import re
from inventory import delimiters

TOKEN = re.compile(r'''//[^\n]*|/\*|\#+["']|"""[\s\S]*?"""|\x27\x27\x27[\s\S]*?\x27\x27\x27|(?:b|r)?'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`[^`\n]+`|\w+|\.\.=|\.\.|\?\?|&&|\|\||==|!=|<=|>=|<<|>>|->|=>|::|\+\+|--|\S''')
NUM = re.compile(r'(0[xX][\da-fA-F_]+|0[bB][01_]+|[\d_]+)([ui](?:8|16|32|64)|[uUlL]*)$')
TYPE = re.compile(r'(U?)Int(8|16|32|64)$')
IDS = set('ExprId ValId BlockId GroupId ChirTypeId StrId FuncId GlobalId DefId ConstId'.split())
CMP = ('==','!=','<','>','<=','>=')
OPS = [('||',), ('&&',), CMP, ('|',), ('^',), ('&',), ('<<','>>'), ('+','-'), ('*','/','%')]


class Skip(Exception):
    """No supported slice in this region."""


def tokens(body, native=False):
    pos = 0
    words, off = [], []
    while m := TOKEN.search(body, pos):
        w = m[0]
        pos = m.end()
        if w.startswith('//'):
            continue
        if w == '/*':
            depth = 1
            for b in re.finditer(r'/\*|\*/', body[pos:]):
                depth += (b[0]=='/*' and not native) - (b[0]=='*/')
                if not depth:
                    pos += b.end()
                    break
            continue
        if w.startswith('#') and len(w)>1:
            end = body.find(w[-1]+w[:-1], pos)
            if end < 0:
                raise Skip()
            pos = end + len(w)
            w = body[m.start():pos]
        off.append(m.start())
        words.append(w)
    return words, off


def dtype(name):
    if name in ('Bool','bool'):
        return 'b'
    if name in IDS:
        return 'u32'
    if m := TYPE.fullmatch(name):
        return ('u' if m[1] else 'i') + m[2]
    return 'ref'


def number(s):
    m = NUM.fullmatch(s)
    if not m or not s[0].isdigit():
        raise Skip()
    return int(m[1].replace('_',''), 0 if s[:2].lower() in ('0x','0b') else 10)


def common(*types):
    ints = [t for t in types if t and t[0] in 'ui']
    if ints:
        return max(ints,key=lambda t:(int(t[1:]),t[0]))
    return 'b' if 'b' in types else 'ref'


def var(s,t):
    return ['input',t,s]


def val(n,t):
    return ['const',t,n]


def relation(op,x,y):
    return [op,'b',x,y]


class Body:
    def __init__(self, rel, row, source):
        self.rel, self.row = rel, row
        self.native = row['kind']=='native'
        a,b = row['span']
        self.code = source[a:b]
        self.base = source.count('\n',0,a)+1
        self.w, self.off = tokens(self.code,self.native)
        self.p = delimiters(self.w)
        self.end = len(self.w)-1
        if self.p.get(0)!=self.end:
            raise Skip()
        self.types = {}
        sig = row['signature']
        for name,t in re.findall(r'(\w+)\s*!?\s*:\s*(\w+)', sig):
            self.types[name] = dtype(t)
        for u,bits,name in re.findall(r'\b(u?)int(8|16|32|64)_t\s+(\w+)',sig):
            self.types[name] = (u or 'i')+bits
        ret = re.search(r'(?:\)|^prop\s+\w+)\s*:\s*(\w+)\s*$',sig)
        self.ret = dtype(ret[1]) if ret else 'ref'

    def top(self,a,b):
        while a < b:
            yield a
            a = self.p[a]+1 if a in self.p and self.p[a]>a else a+1

    def split(self,a,b,sep):
        for i in self.top(a,b):
            if self.w[i]==sep:
                yield a,i
                a=i+1
        yield a,b

    def text(self,a,b):
        return ''.join(self.w[a:b])

    def strip(self,a,b):
        while a < b and self.w[a]=='(' and self.p.get(a)==b-1:
            a,b=a+1,b-1
        if a>=b:
            raise Skip()
        return a,b

    def hint(self,a,b):
        a,b=self.strip(a,b)
        w=self.w
        if a+1==b:
            s=w[a]
            if s in ('true','false'):
                return 'b'
            if s[0].isdigit() and (m:=NUM.fullmatch(s)):
                return m[2] if m[2] and m[2][-1].isdigit() else None
            if s in self.types:
                return self.types[s]
            if s in ('ARENA_INVALID_ID','ARENA_PROVISIONAL_BIT'):
                return 'u32'
        if w[a+1]=='(' and self.p.get(a+1)==b-1 and TYPE.fullmatch(w[a]):
            return dtype(w[a])
        if w[b-2:b]==['.','size']:
            return 'i64'
        if w[b-2:b]==['.','len'] and '/chir/' in self.rel:
            return 'u32'
        if w[b-1] in ('Max','Min') and w[b-2]=='.':
            return dtype(w[b-3])
        return None

    def expr(self,a,b,expected=None,depth=0):
        if depth>22:
            raise Skip()
        a,b=self.strip(a,b)
        w=self.w
        def sub(i,j,t=None):
            return self.expr(i,j,t,depth+1)
        t=self.hint(a,b) or expected or 'ref'
        if a+1==b:
            s=w[a]
            if s in ('true','false'):
                return val(s=='true','b')
            if s[0].isdigit() and NUM.fullmatch(s):
                return val(number(s), t if t[0] in 'ui' else 'i64')
            if s in ('nullptr','NULL') and self.native:
                return val(0,'ref')
            if s in ('ARENA_INVALID_ID','ARENA_PROVISIONAL_BIT'):
                return val(0xffffffff if s.endswith('INVALID_ID') else 0x80000000,'u32')
            if s[0] in '"\'' or s.startswith("b'"):
                if s.startswith("b'") and len(s)==4:
                    return val(ord(s[2]),'u8')
                return ['literal','ref',s]
            if not re.fullmatch(r'\w+|`[^`]+`',s):
                raise Skip()
            return var(s,t)
        top=list(self.top(a,b))
        # Hide generic type arguments in qualified calls.
        generic=set()
        for k,i in enumerate(top):
            if w[i]=='<' and i>a and self.off[i]==self.off[i-1]+len(w[i-1]):
                for j in top[k+1:]:
                    if w[j] in ('>','>>') and w[j+1] in ('(','.','::','{'):
                        generic.update(range(i,j+1))
                        break
                    if w[j] in ('&&','||'):
                        break
        ops=[i for i in top if i not in generic]
        if any(w[i] in ('?',':','??','as','is','=','{','let','=>',',',';') for i in ops):
            return var(''.join(w[a:b]),t)
        for group in OPS:
            for i in reversed(ops):
                op=w[i]
                if i<=a or i>=b-1 or op not in group or w[i-1] in ('!','~','*','+','-','/','&','|','<<','>>'):
                    continue
                if op in ('&&','||'):
                    return relation(op,sub(a,i,'b'),sub(i+1,b,'b'))
                lh,rh=self.hint(a,i),self.hint(i+1,b)
                h=common(lh,rh)
                if h=='ref' and (op in ('<','>','<=','>=') or w[i+1][0].isdigit() or w[a][0].isdigit()):
                    h='i64'
                if op in CMP:
                    return relation(op,sub(a,i,h),sub(i+1,b,h))
                if h=='ref' and t[0] in 'iu':
                    h=t
                if h=='ref' or h=='b':
                    return var(self.text(a,b), t)
                x,y=sub(a,i,h),sub(i+1,b,h)
                return [op,common(x[1],y[1],h),x,y]
        if w[a]=='!':
            return ['!','b',sub(a+1,b,'b')]
        if w[a] in ('-','~') and not self.native or w[a]=='-' and w[a+1][0].isdigit():
            x=sub(a+1,b,t if t[0] in 'iu' else 'i64')
            return ['neg' if w[a]=='-' else '~',x[1],x]
        if w[a+1]=='(' and self.p.get(a+1)==b-1 and TYPE.fullmatch(w[a]):
            return ['cast',dtype(w[a]),sub(a+2,b-1)]
        if w[b-1] in ('Max','Min') and w[b-2]=='.' and t[0] in 'ui':
            n=int(t[1:])-(t[0]=='i')
            return val((1<<n)-1 if w[b-1]=='Max' else -(1<<n) if t[0]=='i' else 0,t)
        if b-a>=5 and w[b-4]=='.' and w[b-2:b]==['(',')']:
            name=self.text(a,b-4)
            if w[b-3] in ('isSome','isNone'):
                tag=var('Some('+name+')','b')
                return tag if w[b-3]=='isSome' else ['!','b',tag]
            if w[b-3]=='isNull':
                return relation('==',var(name,'ref'),val(0,'ref'))
        return var(self.text(a,b),t)

    def guard(self,a,b):
        if self.w[a]=='let' and '<' in self.w[a:b]:
            i=self.w.index('<',a,b)
            if self.w[i+1]=='-' and self.w[a+1]=='Some':
                return var('Some('+self.text(i+2,b)+')','b')
        return self.expr(a,b,'b')

    def block(self,i):
        """Return condition and body bounds, including unbraced native statements."""
        w=self.w
        if w[i+1]!='(' or i+1 not in self.p:
            raise Skip()
        j=self.p[i+1]+1
        if j>=self.end:
            raise Skip()
        if w[j]=='{':
            return i+2,j-1,j+1,self.p[j],self.p[j]+1
        if not self.native or w[j] in ('if','for','while'):
            raise Skip()
        k=next((n for n in self.top(j,self.end) if w[n]==';'),None)
        if k is None:
            raise Skip()
        return i+2,j-1,j,k,k+1

    def stop(self,a,b):
        """First statement boundary. Newlines count only at top level in CJ."""
        for i in self.top(a,b):
            if self.w[i]==';':
                return i
            if not self.native and i>a and '\n' in self.code[self.off[i-1]:self.off[i]] and self.w[i] not in ('.','&&','||') and self.w[i-1] not in ('=','+','-','&&','||','??',',','.'):
                return i
        return b
