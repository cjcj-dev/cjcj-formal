"""Source-bound verification conditions for the Wave 34 compiler checkout."""
from pathlib import Path
from functools import lru_cache
import sys, os, re, hashlib, json, operator
import z3 as z

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SUITE = 'deep_cjcj_chir_opt_wave34'
ROOT = Path(os.environ.get('CJCJ_ROOT', Path(__file__).resolve().parents[3] / "cjcj"))
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
import symbol_coverage as coverage

OPT = 'packages/chir/src/opt/'
CG = 'packages/codegen/src/'
pins, cases = {}, {}

@lru_cache(None)
def source(path):
    raw = (ROOT / path).read_text()
    return raw.splitlines(), coverage.extract_symbols(raw, native=False)

def capture(pattern, body):
    m = re.search(pattern, body)
    if not m:
        raise ValueError(f'unsupported source pattern {pattern} in {body[:95]}')
    return m[1] if m.lastindex == 1 else m.groups()

class Body(str):
    """Only consume executable slices within an exact declaration span."""
    def __new__(cls, path, name, line=None):
        lines, rows = source(path)
        matches, status = coverage.resolve(rows, name, {line} if line else set())
        if status != 'matched' or len(matches) != 1 or not matches[0]['has_body']:
            raise ValueError((path, name, status))
        s = matches[0]
        start = s['line']
        raw = '\n'.join(lines[start-1:s['end_line']])
        body = ' '.join(re.sub(r'//[^\n]*|/\*.*?\*/', '', raw, flags=re.S).split())
        obj = super().__new__(cls, body)
        obj.anchor = dict(repo='cjcj', file=path, line=start, symbol=s['qualified'],
                          pattern=lines[start-1].strip()[:68])
        pins[f"{path}:{start}:{s['qualified']}"] = dict(
            end_line=s['end_line'], decisions=dict(s['decisions']),
            sha256=hashlib.sha256(raw.encode()).hexdigest())
        return obj

    def need(self, *parts):
        for p in parts:
            if p not in self:
                raise ValueError((self.anchor, p))
        return self

    def get(self, pattern):
        return capture(pattern, self)

    def num(self, pattern):
        return int(self.get(pattern), 0)

    def case(self, key):
        for group, expr in re.findall(r'case (.*?) => (.*?)(?= case |$)', self):
            if key in [x.strip().split('.')[-1] for x in group.split('|')]:
                return expr
        raise ValueError((self.anchor, key))

def opt(file, name, line=None):
    return Body(OPT+'Arena'+file+'.cj', name, line)

def cg(file, name, line=None):
    return Body(CG+file+'.cj', name, line)

def helper(name):
    return Body('packages/chir/src/OverflowChecking.cj', name)

def register(body, name, summary, mutation, pre, correct, mutated, hint=True):
    """correct and mutated are postconditions with the SAME specification."""
    if name in cases or not re.fullmatch('[a-z][a-z0-9_]*', name):
        raise ValueError(name)
    if not z.is_bool(correct) or not z.is_bool(mutated) or correct.eq(mutated):
        raise ValueError(f'empty mutation: {name}')
    cases[name] = (dict(model=name, **body.anchor), summary, mutation,
                   z.And(pre), z.Not(correct), z.And(hint, z.Not(mutated)))

def manifest():
    return dict(suite=SUITE, repo='cjcj', anchors=[c[0] for c in cases.values()])

def check_inputs():
    for path, data in [('anchors.json', manifest()), ('sources.json', pins)]:
        if data != json.loads((HERE/path).read_text()):
            raise ValueError(f'{path} drift: review source bindings and models before replay')

def bv(x,w): return z.BitVecVal(x,w)
def low(x,w): return z.Extract(w-1,0,x)
def resize(x,w,signed=False):
    if x.size() >= w: return low(x,w)
    return (z.SignExt if signed else z.ZeroExt)(w-x.size(),x)
def mn(a,b): return z.If(a<=b,a,b)
def mx(a,b): return z.If(a>=b,a,b)
def clamp(x,a,b): return mn(mx(x,a),b)
def inside(x,l,h): return z.And(x>=l,x<=h)

CMP = {'<':operator.lt, '>':operator.gt, '==':operator.eq, '!=':operator.ne,
       '>=':operator.ge, '<=':operator.le}
UCMP = dict(CMP, **{'<':z.ULT, '>':z.UGT, '<=':z.ULE, '>=':z.UGE})
PRED = {'UGE':z.UGE,'UGT':z.UGT,'ULE':z.ULE,'ULT':z.ULT,'SLT':operator.lt,
        'SGT':operator.gt,'SLE':operator.le,'SGE':operator.ge,'EQ':operator.eq,'NE':operator.ne}
OP = {'+':operator.add,'-':operator.sub,'*':operator.mul,'&':operator.and_,
      '|':operator.or_,'^':operator.xor,'<<':operator.lshift,'>>':operator.rshift}
