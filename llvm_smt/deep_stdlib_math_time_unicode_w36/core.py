"""Source selection, expression extraction and paired obligation checking."""
from paired_smt import FORMAL, source_root, check_z3
import json, os, re, sys, operator, ast
from pathlib import Path
from functools import lru_cache
from z3 import *
sys.path.insert(0, str(FORMAL/'engines/symbol_coverage_engine'))
import symbol_coverage as sc
ROOT = source_root("stdlib")
BASE = Path('stdlib/libs/std')
HERE = Path(__file__).resolve().parent
MANIFEST = HERE/'anchors.json'
REPO = 'cangjie-runtime'
SUITE = 'deep_stdlib_math_time_unicode_w36'
anchors = []
models = set()
MIN, MAX = -(1<<63), (1<<63)-1

@lru_cache(None)
def source(file):
    if file.split('/')[0] not in 'math overflow time unicode convert sort collection'.split() or '..' in file:
        raise ValueError(file)
    return (ROOT/BASE/(file+'.cj')).read_text()

@lru_cache(None)
def symbols(file):
    return sc.extract_symbols(source(file), native=False)

def match(s, pat):
    m = re.search(pat, s)
    if not m:
        raise ValueError((pat, s[:400]))
    return m

def nums(s, pat):
    return tuple(int(t,0) for t in match(s,pat).groups())

def require(s,*pieces):
    for p in pieces:
        if p not in s:
            raise ValueError(f"expected {p} in {s[:400]}")

def flat(s):
    return ' '.join(re.sub(r'/\*.*?\*/|//[^\n]*','',s,flags=re.S).split())

class Body:
    def __init__(self,file,key,typed=''):
        row, = [r for r in symbols(file) if r['has_body'] and
                (key in (r['qualified'], r['line'])) and typed in r['signature']]
        self.file, self.row = file,row
        lines = source(file).splitlines()[row['line']-1:row['end_line']]
        self.pattern = lines[0].strip()[:96]
        self.code = flat('\n'.join(lines).split('{',1)[1].rsplit('}',1)[0])
    def need(self,*pieces):
        require(self.code,*pieces)
        return self.code
    def pair(self, model, summary, mutation, bad, *domain):
        """bad(False) and bad(True) share the same domain and specification."""
        if model in models:
            raise ValueError(model)
        models.add(model)
        anchors.append(dict(model=model,repo=REPO,file=str(BASE/(self.file+'.cj')),
                            line=self.row['line'],symbol=self.row['qualified'],pattern=self.pattern))
        solver = Solver()
        solver.set(timeout=5000)
        solver.add(*domain)
        for mut, label, expected, note in [(False,'fixed',unsat,summary),(True,'neg',sat,mutation)]:
            solver.push()
            vc = bad(mut)
            if not is_bool(vc):
                raise TypeError((model,vc))
            solver.add(vc)
            status = check_z3(solver)
            if status != expected:
                detail = solver.model() if status==sat else solver.reason_unknown()
                raise RuntimeError((model,label,str(status),str(detail)))
            print(f'[PASS] {model}/{label}: z3 {str(status).upper()} ({note})')
            solver.pop()

def between(x,a,b):
    return And(x>=a,x<=b)

def table(file,name):
    data = match(source(file),rf'\b{name}: Array<\w+> = \[([^\]]+)\]').group(1)
    return [int(n.strip(),0) for n in data.split(',') if n.strip()]

OPS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
       ast.Div:lambda x,y:x//y if isinstance(x,int) and isinstance(y,int) else x/y,
       ast.Mod:operator.mod,ast.Lt:operator.lt,ast.Gt:operator.gt,ast.LtE:operator.le,
       ast.GtE:operator.ge,ast.Eq:operator.eq,ast.NotEq:operator.ne,
       ast.BitAnd:operator.and_,ast.BitOr:operator.or_,ast.LShift:operator.lshift,
       ast.RShift:operator.rshift,ast.BitXor:operator.xor}
def expr(s,**env):
    """Pure integer/Boolean subset. Division here requires nonnegative operands."""
    def walk(t):
        if isinstance(t,ast.Name): return env[t.id]
        if isinstance(t,ast.Constant) and type(t.value)==int: return t.value
        if isinstance(t,ast.UnaryOp) and isinstance(t.op,ast.USub): return -walk(t.operand)
        if isinstance(t,ast.BinOp): return OPS[type(t.op)](walk(t.left),walk(t.right))
        if isinstance(t,ast.Compare) and len(t.ops)==1:
            return OPS[type(t.ops[0])](walk(t.left),walk(t.comparators[0]))
        if isinstance(t,ast.BoolOp):
            return (And if isinstance(t.op,ast.And) else Or)(*[walk(v) for v in t.values])
        raise ValueError(s)
    return walk(ast.parse(s.replace('&&',' and ').replace('||',' or '),mode='eval').body)

def constants(file):
    env={}
    for name,rhs in re.findall(r'(?m)^const (\w+)(?:: (?:U?Int\d+))? = ([^\n]+)', flat_constants(file)):
        if re.fullmatch(r'[\w ()+*/-]+',rhs):
            env[name]=expr(rhs,**env)
    return env

def flat_constants(file):
    return re.sub(r'\+\n +','+ ',source(file))
