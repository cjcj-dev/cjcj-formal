"""Small, fail-closed expression lifter for the Cangjie/C fragments used here."""
import ast
import hashlib
import operator
import re
from z3 import *
from source import read, coverage, STD

SUITE = 'deep_stdlib_core_ast_regex_wave34'
REPO = 'cangjie-runtime'
U32 = 2**32 - 1
I64 = 2**63 - 1
M = Bool('enable_mutation')
cases = {}
pins = {}
anchors = []

def lift(code, env):
    # Fields, calls and indexed reads are bound by the caller to SSA terms.
    # No source text is evaluated by Python.
    code = code.replace('&&', ' and ').replace('||', ' or ')
    code = re.sub(r'!(?!=)', '~', code)
    code = re.sub(r"\b[br]('(?:\\.|[^'\\])*')",r"\1",code)
    code = re.sub(r'(?<=[\da-fA-F])u(?:8|16|32|64)?\b','', code)
    def visit(t):
        key = ast.unparse(t)
        if key in env: return env[key]
        if isinstance(t,ast.Constant):
            return ord(t.value) if isinstance(t.value,str) else t.value
        if isinstance(t,ast.UnaryOp):
            v = visit(t.operand)
            if isinstance(t.op,ast.USub): return -v
            return Not(v) if is_bool(v) or isinstance(v,bool) else ~v
        if isinstance(t,ast.BoolOp):
            return (And if isinstance(t.op,ast.And) else Or)(*[visit(x) for x in t.values])
        if isinstance(t,ast.BinOp):
            x,y = visit(t.left),visit(t.right)
            if isinstance(t.op,ast.RShift): return LShR(x,y) if is_bv(x) or is_bv(y) else x >> y
            if isinstance(t.op,ast.Div): return IntVal(x)/y if isinstance(x,int) else x/y
            if isinstance(t.op,ast.Mod) and is_bv(x): return URem(x,y)
            return {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
                    ast.Mod:operator.mod,ast.BitXor:operator.xor,ast.BitAnd:operator.and_,
                    ast.BitOr:operator.or_,ast.LShift:operator.lshift}[type(t.op)](x,y)
        if isinstance(t,ast.Compare) and len(t.ops)==1:
            x,y = visit(t.left),visit(t.comparators[0])
            ops = {ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,
                   ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge}
            if is_bv(x) or is_bv(y):
                ops.update({ast.Lt:ULT,ast.LtE:ULE,ast.Gt:UGT,ast.GtE:UGE})
            return ops[type(t.ops[0])](x,y)
        if isinstance(t,ast.Call) and t.func.id in ('UInt32','UInt64','UInt8'):
            width=int(t.func.id[4:])
            v=visit(t.args[0])
            if is_bv(v):
                return ZeroExt(width-v.size(),v) if v.size()<width else Extract(width-1,0,v)
            return Int2BV(v,width)
        raise ValueError((code,key))
    return visit(ast.parse(code.strip(),mode='eval').body)

def changed(actual, fault):
    return If(M, fault, actual)

def flat(s):
    return ' '.join(s.split())

class Body:
    def __init__(self,path,line):
        self.path = path if '.' in path else path+'.cj'
        lines, rows = read(self.path)
        row, = [r for r in rows if r['line']==line and r['has_body']]
        self.symbol=row['qualified']
        result,status=coverage.resolve(rows,self.symbol,{line})
        if status!='matched' or result!=[row]: raise ValueError((self.symbol,status))
        self.line=line
        self.raw='\n'.join(lines[line-1:row['end_line']])
        pins[f'{self.path}:{line}']=hashlib.sha256(self.raw.encode()).hexdigest()
        self.text=flat(re.sub(r'//[^\n]*|/\*.*?\*/','',self.raw,flags=re.S))
        self.pattern=lines[line-1].strip()[:84]

    def need(self,*parts):
        for s in parts:
            if flat(s) not in self.text:
                raise ValueError((self.symbol,self.line,s))
        return self

    def get(self,rx,idx=0):
        hits=re.findall(rx,self.text)
        if len(hits)<=idx: raise ValueError((self.symbol,self.line,rx))
        return hits[idx]

    def num(self,rx,idx=0):
        return int(self.get(rx,idx),0)

    def e(self,s,/,edit=None,**env):
        # Match literally within the extracted (comment-free) declaration.
        p=self.text.index(flat(s))
        expr=self.text[p:p+len(flat(s))]
        a=lift(expr,env)
        if edit is None: return a
        old,new=edit
        if old not in expr: raise ValueError(edit)
        return changed(a,lift(expr.replace(old,new,1),env))

    def branch(self,source,actual,mutant):
        self.need(source)
        return changed(actual,mutant)

    def prove(self,name,summary,mutation,pre,post):
        key=self.path.split('/')[0]+'_'+name
        if key in cases or not is_bool(post): raise ValueError(key)
        cases[key]=(summary,mutation,And(pre,Not(post)))
        anchors.append(dict(model=key,repo=REPO,file=STD+self.path,line=self.line,
                            symbol=self.symbol,pattern=self.pattern))

def span(i,n):
    return And(i>=0,i<n)

def window(a,b,n):
    return And(a>=0,a<=b,b<=n)

def choose(pred,a,b):
    return tuple(If(pred,x,y) for x,y in zip(a,b))

def constants(path,rx):
    return {k:int(v,0) for k,v in re.findall(rx,'\n'.join(read(path+'.cj')[0]))}

def manifest():
    return dict(suite=SUITE,repo=REPO,anchors=anchors)
