"""Source selection, expression lowering, paired obligations and witness checks."""
import sys
sys.dont_write_bytecode = True
import ast
import hashlib
import json
import operator as op
import re
from functools import lru_cache
from pathlib import Path

from z3 import *

from paired_smt import FORMAL, check_z3, source_root

sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
import symbol_coverage as coverage

ROOT = source_root('stdlib')
HERE = Path(__file__).resolve().parent
SUITE = 'deep_stdlib_fs_sync_random_w37'
REPO = 'cangjie-runtime'
MAX = (1 << 63) - 1
U64 = (1 << 64) - 1
MAX32 = (1 << 31) - 1
anchors, hashes, witnesses = {}, {}, {}
quiet = False

def bounds(x, lo=0, hi=MAX):
    return And(lo <= x, x <= hi)

def capture(text, pattern):
    m = re.search(pattern, text)
    if not m:
        raise ValueError(f'Missing production pattern {pattern!r} in {text[:120]}')
    return m.group(1) if len(m.groups()) == 1 else m.groups()

def need(text, *pieces):
    for piece in pieces:
        if piece not in text:
            raise ValueError(f'Missing {piece!r} in {text[:120]}')

@lru_cache(None)
def source(file):
    if not re.fullmatch(r'(?:fs|sync|random|database(?:/sql)?|ast|collection/concurrent)/\w+', file):
        raise ValueError(file)
    rel = f'stdlib/libs/std/{file}.cj'
    raw = (ROOT / rel).read_bytes()
    hashes[rel] = hashlib.sha256(raw).hexdigest()
    text = raw.decode()
    return rel, text.splitlines(), coverage.extract_symbols(text, native=False)

def const(file, name):
    raw = capture('\n'.join(source(file)[1]), rf'\b(?:const|let) {name}(?:: \w+)? = ([0-9a-fA-Fx_]+(?: << \d+)?)')
    n, *shift = raw.split(' << ')
    return int(n, 0) << (int(shift[0]) if shift else 0)

# Only a small, explicit scalar expression language. No execution of source code.
OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv,
       ast.Mod: op.mod, ast.BitAnd: op.and_, ast.BitOr: op.or_, ast.BitXor: op.xor,
       ast.LShift: op.lshift, ast.RShift: op.rshift, ast.Eq: op.eq, ast.NotEq: op.ne,
       ast.Lt: op.lt, ast.Gt: op.gt, ast.LtE: op.le, ast.GtE: op.ge}

def scalar(code, **env):
    code = code.replace('Duration.Zero', '0').replace('.load()', '').replace('()', '')
    code = re.sub(r'(?<=\w)\.(?=\w)', '_', code)
    code = re.sub(r'!(?!=)', ' not ', code.replace('||', ' or ').replace('&&', ' and '))
    def walk(t):
        if isinstance(t, ast.Name):
            return env[t.id]
        if isinstance(t, ast.Constant) and type(t.value) == int:
            return t.value
        if isinstance(t, ast.BoolOp):
            return (And if isinstance(t.op, ast.And) else Or)(*[walk(v) for v in t.values])
        if isinstance(t, ast.UnaryOp):
            return {ast.Not: Not, ast.USub: op.neg}[type(t.op)](walk(t.operand))
        if isinstance(t, ast.Compare) and len(t.ops) == 1:
            return OPS[type(t.ops[0])](walk(t.left), walk(t.comparators[0]))
        if isinstance(t, ast.BinOp):
            a, b = walk(t.left), walk(t.right)
            if isinstance(t.op, ast.RShift) and is_int(a):
                return a / (1 << b)  # nonnegative size domain
            return OPS[type(t.op)](a, b)
        raise ValueError(code)
    return walk(ast.parse(code.strip(), mode='eval').body)

class Body:
    def __init__(self, file, line, *pieces):
        rel, lines, rows = source(file)
        row, = [r for r in rows if r['line'] == line and r['has_body']]
        self.symbol = row['qualified']
        chosen, status = coverage.resolve(rows, self.symbol, {line})
        if status != 'matched' or chosen != [row]:
            raise ValueError((file, line, self.symbol, status))
        self.anchor = dict(repo=REPO, file=rel, line=line, symbol=self.symbol,
                           pattern=lines[line-1].strip()[:90])
        raw = '\n'.join(lines[line-1:row['end_line']])
        self.text = ' '.join(re.sub(r'//[^\n]*|/\*.*?\*/', '', raw, flags=re.S).split())
        need(self.text, *pieces)

    def pair(self, key, old, new, pre, holds, *, occurrence=0):
        """Mutate a specific occurrence, re-lower, and negate the same postcondition."""
        places = list(re.finditer(re.escape(old), self.text))
        if not places:
            raise ValueError((key, old, self.text))
        m = places[occurrence]
        changed = self.text[:m.start()] + new + self.text[m.end():]
        good, bad = holds(self.text), holds(changed)
        if not is_bool(good) or not is_bool(bad) or good.eq(bad) or key in anchors:
            raise ValueError(f'{key}: duplicate or ineffective translation')
        s = Solver()
        s.set(timeout=5000)
        s.add(pre)
        for mode, prop, want in [('fixed', good, unsat), ('neg', bad, sat)]:
            s.push()
            s.add(Not(prop))
            status = check_z3(s)
            if status != want:
                detail = s.model() if status == sat else s.reason_unknown()
                raise AssertionError(f'{key}/{mode}: {status} {detail}\n{prop}')
            s.pop()
        anchors[key] = dict(model=key, **self.anchor)
        if not quiet:
            print(f'[PASS] {key}/fixed: z3 UNSAT ({self.symbol} {key.replace("_", " ")})')
            print(f'[PASS] {key}/neg: z3 SAT ({old} -> {new})')

    def test(self, key, expr, mutant, pre, post, **env):
        # Locate the scalar site in this declaration, then lower its actual tokens.
        start = self.text.index(expr)
        suffix = len(self.text) - start - len(expr)
        self.pair(key, expr, mutant, pre,
                  lambda t: post(scalar(t[start:len(t)-suffix], **env)))

def witness(key, conditions, **fields):
    s = Solver()
    s.set(timeout=5000)
    s.add(conditions)
    if check_z3(s) != sat:
        raise AssertionError(key)
    model = s.model()
    witnesses[key] = {k: str(model.eval(v, model_completion=True)) for k,v in fields.items()}

def manifest():
    return dict(suite=SUITE, repo=REPO, anchors=list(anchors.values()))
