#!/usr/bin/env python3
"""Source-driven VCGen suite for cjcj-runtime. --write-anchors regenerates anchors.json and results.json."""
import json
import multiprocessing as mp
import os
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), os.environ.get('SYMCOV', str(Path(__file__).resolve().parents[2] / "engines/symbol_coverage_engine"))]
import cjparse as C
import symbol_coverage as S

ROOT = Path(os.environ.get('RT_ROOT', Path(__file__).resolve().parents[3] / "cjcj-runtime"))
SUITE = 'vcgen_runtime'
G = {}
VIS = r'(?:(?:public|private|internal|protected|static)\s+)*'
CONST = re.compile(r'^([ \t]*)(' + VIS + r')(?:const|let)\s+(\w+)[ \t]*(?::[ \t]*([\w<>]+))?[ \t]*=[ \t]*(.+)$', re.M)
FIELD = re.compile(r'\b(?:let|var)\s+(\w+)[ \t]*:[ \t]*([\w<>]+)')
GVAR = re.compile(r'^' + VIS + r'var\s+(\w+)[ \t]*(?::[ \t]*([\w<>]+))?[ \t]*=[ \t]*(?:\d\w*?([ui])(8|16|32|64)\b)?', re.M)


def parse(path):
    src = path.read_bytes().decode('utf-8-sig')
    rel = path.relative_to(ROOT).as_posix()
    nls = [m.start() for m in re.finditer('\n', src)]
    fns = []
    syms = S.extract_symbols(src, path.suffix != '.cj')
    for s in syms:
        if s['has_body']:
            try:
                fns.append((s, C.parse_symbol(src, s, nls), None))
            except (C.PErr, IndexError, ValueError, RecursionError) as e:
                fns.append((s, None, repr(e)))
    consts = []
    for m in CONST.finditer(src):
        if m[1] and 'static' not in m[2]:
            continue
        text = m[5].split('//')[0].strip()
        try:
            p = C.P(C.lex('{' + text + '\n}', 0), lambda pos: 0)
            p.eat('{')
            e = p.expr()
            p.eat('}')
            consts.append((m[3], m[4], e, text))
        except (C.PErr, IndexError, ValueError):
            consts.append((m[3], m[4], ('unk', (0, 0)), text))
    gv = [(m[1], m[2] or (m[3] and ('UInt' if m[3] == 'u' else 'Int') + m[4])) for m in GVAR.finditer(src)]
    return rel, fns, consts, FIELD.findall(src), gv, len(syms), src.split('\n')


def one(pairs):
    d = defaultdict(set)
    for k, v in pairs:
        d[k].add(v)
    return {k: next(iter(v)) for k, v in d.items() if len(v) == 1}


def contracts(i):
    """One inference round: preconditions each function of file i places on its pointer parameters."""
    import vcgen
    rel, fns = G['files'][i]
    out = {}
    for s, fn, _ in fns:
        if fn and s['qualified'] == s['name']:
            try:
                c = vcgen.Ex(G, rel.split('/')[1], rel, fn).go().contract
            except (RecursionError, vcgen.z3.Z3Exception):
                continue
            c = {k: v for k, v in c.items() if v != (1, False)}
            if c:
                out[rel.split('/')[1], s['name']] = c
    return out


def solve(job):
    import vcgen
    i, js = job
    sv = vcgen.z3.Solver()
    sv.set('timeout', 5000)
    rel, fns = G['files'][i]
    res = []
    for j in js:
        s, fn, err = fns[j]
        r = dict(file=rel, line=s['line'], symbol=s['qualified'], sig=s['signature'])
        if fn is None:
            r['err'] = err
        else:
            try:
                r.update(vcgen.verify(G, rel.split('/')[1], rel, fn, sv))
            except (RecursionError, vcgen.z3.Z3Exception) as e:
                r['err'] = type(e).__name__
        res.append(r)
    return res


def pipeline():
    paths = [p for p in sorted((ROOT / 'packages').rglob('*')) if p.is_file() and S.production(p.relative_to(ROOT))]
    n = min(32, os.cpu_count())
    ctx = mp.get_context('fork')
    with ctx.Pool(n) as p:
        parsed = p.map(parse, paths, 1)
    funcs, consts, rets, mrets, fields, gl = defaultdict(list), defaultdict(list), [], [], [], {}
    for rel, fns, cs, fs, gv, _, _ in parsed:
        pkg = rel.split('/')[1]
        for s, fn, _ in fns:
            if fn:
                top = s['qualified'] == s['name']
                (rets if top else mrets).append((s['name'], fn[1]))
                if top:
                    for k in ((pkg, s['name']), s['name']):
                        funcs[k].append((pkg, rel) + tuple(fn))
        for a, ty, e, txt in cs:
            for k in ((pkg, a), a):
                consts[k].append((rel, ty, e, txt))
        fields += fs
        gl.update({(pkg, a): t for a, t in gv if t})
    G.update(files=[(x[0], x[1]) for x in parsed], funcs=dict(funcs), consts=dict(consts), rets=one(rets), mrets=one(mrets), fields=one(fields), globals=gl, contracts={})
    for _ in range(3):
        with ctx.Pool(n) as p:
            new = {}
            for d in p.imap_unordered(contracts, range(len(parsed)), 1):
                new.update(d)
        G['contracts'] = new
    jobs = [(i, range(a, min(a + 10, len(fns)))) for i, (_, fns) in enumerate(G['files']) for a in range(0, len(fns), 10)]
    # Dispatch the largest batches first to avoid a long tail of idle workers.
    # Keep the same functions and solver order within every batch.
    def batch_size(job):
        i, js = job
        fns = G['files'][i][1]
        return sum(fns[j][0]['end_line'] - fns[j][0]['line'] + 1 for j in js)

    jobs.sort(key=batch_size, reverse=True)
    with ctx.Pool(n) as p:
        rows = [r for b in p.imap_unordered(solve, jobs, 1) for r in b]
    rows.sort(key=lambda r: (r['file'], r['line'], r['symbol']))
    return rows, sum(x[5] for x in parsed), {x[0]: x[6] for x in parsed}


def main():
    t0 = time.time()
    rows, total, text = pipeline()
    anchors, out, kinds = [], [], Counter()
    for r in rows:
        b = r.get('best')
        if not b:
            continue
        stem = re.sub(r'\W', '_', r['file'].removeprefix('packages/').removesuffix('.cj').replace('/src', ''))
        name = re.sub(r'\W', '_', r['symbol'])
        r['model'] = m = f"vcrt_{stem}_{name}_L{r['line']}"
        out.append(f"[PASS] {m}/fixed: z3 UNSAT ({b['kind']} at line {b['line']}: {b['text']}; {b['npc']} path facts)")
        out.append(f"[PASS] {m}/neg: z3 SAT ({b['mtext']} at line {b['mline']})")
        kinds[b['kind']] += 1
        sym = r['symbol'] if S.SIMPLE.fullmatch(r['symbol']) else re.sub(r'^operator (?:const )?', '', r['sig'])
        anchors.append(dict(model=m, repo='cjcj-runtime', file=r['file'], line=r['line'], symbol=sym, pattern=text[r['file']][r['line'] - 1].strip()[:100]))
    if '--write-anchors' in sys.argv:
        (HERE / 'anchors.json').write_text(json.dumps(dict(suite=SUITE, repo='cjcj-runtime', anchors=anchors), indent=1) + '\n')
        (HERE / 'results.json').write_text(json.dumps(rows, indent=0) + '\n')
    manifest = json.loads((HERE / 'anchors.json').read_text())['anchors']
    want = {a['model'] for a in manifest}
    got = {a['model'] for a in anchors}
    print('\n'.join(out))
    for m in sorted(want ^ got):
        print(f'[FAIL] {m}: anchored set and proved set differ')
    n, wall = len(anchors), time.time() - t0
    print('classes: ' + ', '.join(f'{k}={v}' for k, v in kinds.most_common()))
    print(f'symbols: {n} of {total} ({100 * n / total:.2f}%), {len(rows)} with bodies')
    ok = manifest == anchors and len(got) == n > 0
    if not ok:
        print("[FAIL] extracted anchors differ from the manifest")
    print(f"{'PASS' if ok else 'FAIL'} {SUITE}: {n} proofs UNSAT, {n} negative controls caught ({wall:.1f}s)")
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
