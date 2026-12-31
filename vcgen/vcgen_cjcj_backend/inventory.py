"""Backend scope and source spans from the official coverage engine."""
import bisect
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
FORMAL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
from symbol_coverage import extract_symbols, lex, delimiters, resolve, production

ROOT = Path(os.environ.get('CJCJ_ROOT', Path(__file__).resolve().parents[3] / "cjcj"))
TREES = ['packages/' + k for k in 'browser chir codegen driver lltext plugin wasmemit cjc'.split()] + ['llvm_passes/lib']


def files():
    for tree in TREES:
        for path in sorted((ROOT / tree).rglob('*')):
            rel = path.relative_to(ROOT)
            if production(rel) and path.is_file():
                yield rel.as_posix()


def read(rel):
    source = (ROOT / rel).read_text(encoding='utf-8-sig')
    native = not rel.endswith('.cj')
    rows = extract_symbols(source, native=native)
    words, offsets = lex(source, native=native)
    pairs = delimiters(words)
    lines = [0] + [i+1 for i, c in enumerate(source) if c == '\n']
    for r in rows:
        if not r['has_body']:
            continue
        start = lines[r['line']-1] + r['column'] - 1
        i = bisect.bisect_left(offsets, start)
        while words[i] != '{' or i not in pairs or bisect.bisect_right(lines, offsets[pairs[i]]) != r['end_line']:
            i += 1
        r['span'] = (offsets[i], offsets[pairs[i]] + 1)
    return source, rows
