"""Generate anchors.json from the same extractor records the proofs use."""
import json, re
from pathlib import Path
import src, specs

HERE = Path(__file__).resolve().parent


def models():
    """Yield (id, repo, file, row, kind, payload). Memory-safety models come from auto.json, domain laws from specs.py."""
    seen = {}
    for x in json.loads((HERE / 'auto.json').read_text()):
        rows = [r for r in src.load(x['repo'], x['file'])[1] if r['line'] == x['line'] and r['qualified'] == x['qualified'] and r['has_body']]
        base = 'mem_' + re.sub(r'\W+', '_', Path(x['file']).stem + '_' + x['qualified']).strip('_') + '_' + x['law']
        seen[base] = seen.get(base, 0) + 1
        yield base + (f'_{seen[base]}' if seen[base] > 1 else ''), x['repo'], x['file'], (rows or [None])[0], 'mem', x
    for s in specs.SPECS:
        yield 'dom_' + s['id'], s['repo'], s['file'], src.find(s['repo'], s['file'], s['sym'], s['nth']), 'dom', s


if __name__ == '__main__':
    out = []
    for id, repo, rel, row, _, _ in models():
        line = src.load(repo, rel)[0].split('\n')[row['line'] - 1]
        out.append(dict(model=id, repo=repo, file=rel, line=row['line'], symbol=row['qualified'], pattern=line.strip()[:100]))
    (HERE / 'anchors.json').write_text(json.dumps(dict(suite='deep_stdlib_stdx_safety', repo='cangjie-stdx', anchors=out), indent=2) + '\n')
    print(len(out), 'anchors', len({(a['file'], a['line']) for a in out}), 'symbols')
