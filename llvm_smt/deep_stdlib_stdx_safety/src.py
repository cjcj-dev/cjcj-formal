"""Locate functions with the symbol coverage extractor and parse their bodies from the checked-out source."""
import os, re, sys
from pathlib import Path
sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
import symbol_coverage as cov
import front

ROOT = {'cangjie-runtime': Path(os.environ.get('STDLIB_ROOT', '/root/cj_build/wt_010_int_stdlib')),
        'cangjie-stdx': Path(os.environ.get('STDX_ROOT', '/root/cj_build/wt_010_perf_stdx_v2'))}
_c = {}


def load(repo, rel):
    k = repo, rel
    if k not in _c:
        s = (ROOT[repo] / rel).read_text(encoding='utf-8-sig')
        _c[k] = s, cov.extract_symbols(s, native=not rel.endswith('.cj'))
    return _c[k]


def text(repo, rel, row):
    """Return (header, body) of one declaration."""
    s, _ = load(repo, rel)
    a = 0
    for _ in range(row['line'] - 1):
        a = s.index('\n', a) + 1
    d, i, h = 0, a, None
    for m in front.TOK.finditer(s, a):
        k, v = m.lastgroup, m.group()
        if k in ('op',):
            if v == '{' and d == 0:
                h = m.start()
            if v in '({[':
                d += 1
            elif v in ')}]':
                d -= 1
                if v == '}' and d == 0 and h is not None:
                    return s[a:h], s[h:m.end()]
    raise front.Unsupported('body')


def params(header, native):
    o = header.index('(')
    d, cur, out, ang = 0, '', [], 0
    for c in header[o:]:
        if c in '([':
            d += 1
            if d == 1:
                continue
        if c in ')]':
            d -= 1
            if d == 0:
                break
        if c == '<':
            ang += 1
        if c == '>':
            ang -= 1
        if c == ',' and d == 1 and ang <= 0:
            out.append(cur); cur = ''
            continue
        cur += c
    out.append(cur)
    r = []
    for p in out:
        p = ' '.join(p.split())
        if not p or p == 'void':
            continue
        if native:
            m = re.match(r'(.*?)(\w+)\s*(\[\w*\])?$', p)
            if m:
                r.append((m[2], (m[1] + ('*' if m[3] else '')).strip()))
        else:
            p = p.split('=')[0]
            n, _, t = p.partition(':')
            r.append((n.replace('let ', '').replace('var ', '').strip().rstrip('!').split()[-1], t.strip()))
    return r


def find(repo, rel, name, nth=0):
    _, rows = load(repo, rel)
    hit = [r for r in rows if r['has_body'] and (r['qualified'] == name or r['name'] == name)]
    if not hit:
        raise KeyError(f'{rel}:{name}')
    return hit[nth]


_p = {}


def package_const(repo, rel, k):
    """Value, width and signedness of a literal constant declared anywhere in the same package directory."""
    d = (ROOT[repo] / rel).parent
    if d not in _p:
        t = {}
        w = dict(Int64=(64, True), UInt64=(64, False), Int32=(32, True), UInt32=(32, False), UInt16=(16, False), UInt8=(8, False), Byte=(8, False))
        for f in sorted(d.glob('*.cj')):
            for m in re.finditer(r'(?:const|let)\s+([A-Z][A-Z0-9]*_\w+)\s*(?::\s*(\w+))?\s*=\s*([^\n/]+)', f.read_text(encoding='utf-8-sig')):
                e = m[3].strip()
                g = re.search(r'\d([ui])(8|16|32|64)\b', e)
                ty = w.get(m[2], (int(g[2]), g[1] == 'i') if g else (64, True))
                e = re.sub(r'(?<=[0-9a-fA-F])[ui](8|16|32|64)\b', '', e)
                e = re.sub(r'UInt(\d+)\.Max', lambda z: str(2**int(z[1]) - 1), e)
                e = re.sub(r'Int(\d+)\.Max', lambda z: str(2**(int(z[1]) - 1) - 1), e)
                e = re.sub(r"(?:UInt|Int)\d+\(", '(', e)
                if re.fullmatch(r'(?:0x[0-9a-fA-F_]+|0b[01_]+|[\d_]+|[-+*|&()<> ])+', e):
                    try:
                        t.setdefault(m[1], (eval(e), *ty))
                    except Exception:
                        pass
        _p[d] = t
    return _p[d].get(k)
