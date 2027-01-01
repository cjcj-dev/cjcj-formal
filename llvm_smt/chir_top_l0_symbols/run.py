#!/usr/bin/env python3
"""Run the checks, then check the successful child transcript with the wave29 scorer."""
import os
import sys
import tempfile
from pathlib import Path
sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", tempfile.gettempdir())
import json
import subprocess
from types import SimpleNamespace
from core import HERE, ROOT, counts, require, check_model

sys.path.insert(0, str(HERE.parents[1] / 'engines/symbol_coverage_engine'))
import symbol_coverage as sc
from build_evidence import paired


def inventory():
    files, targets = {}, {}
    for line in (HERE / 'sources.sha256').read_text().splitlines():
        sha, path = line.split()
        require(sc.digest(ROOT / path) == sha, 'source drift ' + path)
        rows = sc.extract_symbols((ROOT / path).read_text())
        for row in rows:
            row['level'] = 'L0'
        files['cjcj', path] = dict(symbols=rows, sha256=sha)
    for key, path, model, anchor in sc.entries(json.loads((HERE / 'anchors.json').read_text())):
        for symbol, lines in sc.references(anchor):
            hit, reason = sc.resolve(files[key, path]['symbols'], symbol, lines)
            require(len(hit) == 1 and hit[0]['branches'] == anchor['decisions'], symbol + ' ' + reason)
            targets[symbol] = (model, hit[0])
    require(len(targets) == 12 and sum(s['branches'] for _, s in targets.values()) == 2084, 'inventory')
    return files, targets


def replay():
    import ranges, arrays, passes, tables
    for name, fn in [('range_analysis', ranges.run), ('array_aliases', arrays.aliases),
                     ('array_init', arrays.initialization), ('dispatch', passes.dispatch),
                     ('replay', passes.replay), *tables.models()]:
        check_model(name, fn)
    require(counts['negative'] >= 12, 'insufficient mutants')
    print(f"PASS {counts['proof']} nonvacuous Z3 proofs, {counts['negative']} negative controls rejected, "
          f"{counts['finding']} expected counterexamples, {counts['states']} BFS states")


def verify():
    files, targets = inventory()
    result = subprocess.run([sys.executable, '-B', str(HERE / 'run.py'), '--models'],
                            cwd=HERE, stdout=subprocess.PIPE, text=True)
    print(result.stdout, end='')
    result.check_returncode()
    # The installed engine only has wave24/25 external-root switches.
    suite = 'wave25/' + HERE.name
    names = {m for m, _ in targets.values()}
    receipts = paired(suite, names, result.stdout)
    require(names == receipts.keys(), f'missing receipts {names - receipts.keys()}')
    book = dict(sources={k + '/' + p: f['sha256'] for (k,p), f in files.items()},
                runs={suite: dict(exit_code=result.returncode, suite_hash=sc.fingerprint(HERE), models=receipts)})
    # SAT witnesses can vary. The parent llvm_smt receipt hashes even nested .txt files.
    with tempfile.TemporaryDirectory() as tmp:
        evidence = Path(tmp) / 'verification_evidence.json'
        evidence.write_text(json.dumps(book, indent=2) + '\n')
        args = SimpleNamespace(formal=HERE, wave24=HERE / 'unused', wave25=HERE.parent, evidence=evidence)
        sc.score(files, args)
    for symbol, (model, row) in targets.items():
        require(any(e == dict(level='L2', suite=suite, scope=model) for e in row.get('evidence', [])), symbol)
    print('symbol_coverage.score verified 12/12 L0 -> L2 (2084 static decisions, local evidence)')


if __name__ == '__main__':
    if sys.argv[1:] == ['--models']:
        inventory()
        replay()
    else:
        verify()
