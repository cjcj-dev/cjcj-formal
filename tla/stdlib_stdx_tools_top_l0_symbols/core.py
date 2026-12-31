"""Source locks, non-vacuous proof queries and mutation tests."""
from pathlib import Path
import json, os, re, hashlib
from z3 import *

HERE = Path(__file__).resolve().parent
ROOT = Path('/root/cj_build')
REPOS = dict(
    stdlib=Path(os.environ.get('STDLIB_ROOT', str(ROOT / 'wt_010_stdlib'))),
    stdx=Path(os.environ.get('STDX_ROOT', str(ROOT / 'wt_010_perf_stdx'))),
    tools=Path(os.environ.get('TOOLS_ROOT', os.environ.get('CJCJ_TOOLS_ROOT', str(ROOT / 'wt_010_tools')))),
)
DEP_PREFIXES = {
    'wt_010_stdlib/': REPOS['stdlib'],
    'wt_010_perf_stdlib/': REPOS['stdlib'],
    'wt_010_perf_stdx/': REPOS['stdx'],
    'wt_010_tools/': REPOS['tools'],
    'wt_010_fix_tools/': REPOS['tools'],
}
ROWS = json.loads((HERE/'anchors.json').read_text())['anchors']
SRC, BODY, MODELS = {}, {}, {}

def require(test, what):
    if not test:
        raise AssertionError(what)

def _resolve_dep(rel: str) -> Path:
    for pref, base in DEP_PREFIXES.items():
        if rel.startswith(pref):
            return base / rel[len(pref):]
    return ROOT / rel

def load_sources():
    for row in ROWS:
        name = row['model']
        path = REPOS[row['repo']]/row['file']
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == row['sha256'], f'source drift {path}')
        SRC[name] = data.decode('utf-8-sig')
        BODY[name] = '\n'.join(SRC[name].splitlines()[row['line']-1:row['end']])
    for entry in (HERE/'dependencies.sha256').read_text().splitlines():
        sha, path = entry.split(None, 1)
        require(hashlib.sha256(_resolve_dep(path).read_bytes()).hexdigest() == sha, path)

def model(fn):
    require(fn.__name__ not in MODELS, fn.__name__)
    MODELS[fn.__name__] = fn
    return fn

def choose(*arms):
    value = arms[-1]
    for guard, result in reversed(arms[:-1]):
        value = If(guard,result,value)
    return value

def lookup(x, pairs, default=-1):
    return choose(*[(x == k,v) for k,v in pairs],default)

def one(x,*values):
    return Or(*[x==v for v in values])

def between(x,lo,hi):
    return And(x>=lo,x<=hi)

def pairs(xs):
    return [(xs[i],xs[j]) for i in range(len(xs)) for j in range(i+1,len(xs))]

class Check:
    def __init__(self, name):
        self.name = name
        self.s = BODY[name]
        self.count = self.controls = self.findings = 0

    def proof(self, label, pre, ok, mutant=None):
        solver = Solver()
        solver.set(timeout=12000)
        solver.add(pre)
        require(solver.check()==sat, 'empty domain '+label)
        solver.push()
        solver.add(Not(ok))
        result = solver.check()
        if result != unsat:
            raise AssertionError((label,solver.model() if result==sat else solver.reason_unknown()))
        solver.pop()
        print('  UNSAT',label)
        self.count += 1
        if mutant is not None:
            description, mutated_ok = mutant
            solver.add(Not(mutated_ok))
            require(solver.check()==sat, 'control survived '+description)
            print('REJECT',description,'SAT',str(solver.model()).replace('\n',' '))
            self.controls += 1

    def cover(self, label, domain, guards):
        """Every listed outcome needs a feasible input in the stated domain."""
        solver=Solver()
        solver.set(timeout=12000)
        solver.add(domain)
        for name,guard in guards.items():
            require(solver.check(guard)==sat,(label,name,'infeasible'))
        print('  SAT',label,'reachable',', '.join(map(str,guards)))

    def finding(self,label,condition,**values):
        solver = Solver()
        solver.set(timeout=12000)
        solver.add(condition)
        require(solver.check()==sat, 'missing witness '+label)
        m=solver.model()
        print('[FIND]',label,'SAT',*(f'{k}={m.eval(v,model_completion=True)}' for k,v in values.items()))
        self.findings += 1

    def table(self, actual, expected, count, default=-1, other=-1, keys=None, pre=True):
        # Symbols are interned. One extra tag denotes every unlisted key.
        require(len(actual)==count and len(dict(actual))==count and len(expected)==count,self.name)
        require(set(dict(actual))==set(expected),self.name+' missing or extra cases')
        tags = keys or {k:i for i,k in enumerate(expected)}
        alphabet = list(dict.fromkeys([*expected.values(),*[v for k,v in actual],default,other]))
        encode=alphabet.index
        x=Int('tag')
        a=[(tags[k],encode(v)) for k,v in actual]
        b=[(tags[k],encode(v)) for k,v in expected.items()]
        impl=lookup(x,a,encode(default))
        spec=lookup(x,b,encode(other))
        require(len(set(tags.values()))==count,'tag collision')
        if pre is not True:
            self.cover('input tags',pre,{k:x==tag for k,tag in tags.items()})
        # Rewire one real action. Distinct tags and default are also tested.
        bad=lookup(x,[(a[0][0],a[1][1] if a[1][1]!=a[0][1] else encode(other)),*a[1:]],encode(default))
        self.proof(f'{count} actions and fallback',pre,impl==spec,('misroute first case',bad==spec))

def run():
    load_sources()
    require(len(ROWS)==len(MODELS)==len(SRC)==29 and set(MODELS)==set(SRC),'coverage mismatch')
    checks=[]
    for row in ROWS:
        name=row['model']
        print('MODEL',name,flush=True)
        c=Check(name)
        MODELS[name](c)
        require(c.count and c.controls,name)
        checks.append(c)
    print(f'{sum(c.count for c in checks)} Z3 proofs, {sum(c.controls for c in checks)} rejected negative controls, '
          f'{sum(c.findings for c in checks)} SAT findings, {len(checks)} symbols, {sum(r["decisions"] for r in ROWS)} decision points')

