"""Checked source slices, small Cangjie expression translator, and paired VCs."""
import hashlib, json, operator, os, re, sys
from functools import lru_cache
from pathlib import Path
from z3 import *

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL/'engines/symbol_coverage_engine'))
import symbol_coverage as coverage

HOME = Path(__file__).resolve().parent
ROOT = Path(os.environ.get('TOOLS_ROOT',Path(__file__).resolve().parents[3] / "cjcj-tools"))
SUITE = 'tools_deep_wave34'
MAX = (1<<63)-1
U64 = (1<<64)-1
anchors, pins = [], {}
solver = Solver()
solver.set(timeout=5000)

@lru_cache(None)
def source(file):
    src = (ROOT/file).read_text()
    return src.splitlines(), coverage.extract_symbols(src, native=False)

OPS = {'||':Or, '&&':And, '==':operator.eq, '!=':operator.ne, '<':operator.lt,
       '>':operator.gt, '<=':operator.le, '>=':operator.ge, '+':operator.add,
       '-':operator.sub, '*':operator.mul, '/':operator.truediv, '%':operator.mod}
PREC = {op:i for i, group in enumerate(('||','&&','== != < > <= >=','+ -','* / %'),1)
        for op in group.split()}

def translate(expr, atoms):
    """Parse operators from the actual matched source. Atoms model loads and API results."""
    tokens = re.compile('|'.join(map(re.escape, sorted(atoms,key=len,reverse=True)))+
                        r'|\d+|!=|==|>=|<=|&&|\|\||[!()+*/%<>-]|\S').findall(expr)
    def read(level):
        tok = tokens.pop(0)
        if tok == '(':
            left = read(1)
            if tokens.pop(0) != ')': raise ValueError(expr)
        elif tok == '!': left = Not(read(6))
        elif tok in atoms: left = atoms[tok]
        else: left = IntVal(int(tok))
        while tokens and PREC.get(tokens[0],0) >= level:
            op = tokens.pop(0)
            left = OPS[op](left,read(PREC[op]+1))
        return left
    out = read(1)
    if tokens: raise ValueError((expr,tokens))
    return out

class Body:
    def __init__(self,path,name,signature=''):
        pkg,rel=path.split('/',1)
        file=f'packages/{pkg}/src/{rel}.cj' if pkg!='lsp' else f'packages/lsp/protocol/src/{rel}.cj'
        lines,rows=source(file)
        hits=[s for s in rows if name in (s['qualified'],s['name']) and
              signature in s['signature'] and s['has_body']]
        if len(hits)!=1: raise ValueError((path,name,signature,hits))
        s=hits[0]
        sym=s['qualified']
        line=s['line']
        resolved,status=coverage.resolve(rows,sym,{line})
        if status!='matched' or resolved!=hits: raise ValueError((sym,status))
        self.anchor=dict(repo='cjcj-tools',file=file,line=line,symbol=sym,
                         pattern=lines[line-1].strip()[:88])
        self.raw='\n'.join(lines[line-1:s['end_line']])[s['column']-1:]
        pins[f'{file}:{line}:{sym}']=hashlib.sha256(self.raw.encode()).hexdigest()
        self.body=' '.join(re.sub(r'(?m)^\s*//.*$','',self.raw).split())
        self.pkg=pkg

    def match(self,rx):
        m=re.search(rx,self.body)
        if not m: raise ValueError((self.anchor,rx))
        return m
    def need(self,*parts):
        cursor=0
        for part in parts:
            try: cursor=self.body.index(part,cursor)+len(part)
            except ValueError: raise ValueError((self.anchor,part))
    def num(self,rx):
        return int(self.match(rx)[1],0)
    def expr(self,rx,atoms):
        return translate(self.match(rx)[1],atoms)
    def check(self,name,pre,original,mutant,post,mutation):
        model=self.pkg+'_'+name
        if any(a['model']==model for a in anchors): raise ValueError(model)
        anchors.append(dict(model=model,**self.anchor))
        solver.push()
        solver.add(pre)
        for tag,value,expected,desc in [('fixed',original,unsat,name.replace('_',' ')),
                                        ('neg',mutant,sat,mutation)]:
            solver.push()
            condition=post(value)
            if not is_bool(condition): raise TypeError(model)
            solver.add(Not(condition))
            result=solver.check()
            if result!=expected:
                raise RuntimeError((model,tag,result,solver.model() if result==sat else
                                    solver.reason_unknown(),condition))
            solver.pop()
            print(f'[PASS] {model}/{tag}: z3 {str(result).upper()} ({desc})')
        solver.pop()

def nonneg(*xs):
    return And(*[And(x>=0,x<=MAX) for x in xs])

def finish(freeze):
    data={'anchors.json':dict(suite=SUITE,repo='cjcj-tools',anchors=anchors),
          'bodies.json':pins}
    for name,obj in data.items():
        path=HOME/name
        if freeze: path.write_text(json.dumps(obj,indent=2)+'\n')
        if json.loads(path.read_text())!=obj: raise ValueError('source or manifest drift: '+name)
