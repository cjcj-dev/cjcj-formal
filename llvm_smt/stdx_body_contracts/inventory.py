"""Bind the historical coverage coordinates to both reviewed stdx revisions."""
import csv
import json
from pathlib import Path
import sys

from paired_smt import FORMAL

sys.path.insert(0, str(FORMAL / 'engines/symbol_coverage_engine'))
import symbol_coverage as sc

MANIFEST = Path(__file__).with_name('anchors.json')


def model_id(path, symbol, line):
    if symbol in ('ArrayBuilder.init', 'Option.missing'):
        return ('tls.' if '/net/' in path else 'crypto.') + symbol
    if symbol == 'implSyntax':
        return {35: 'ParserSyntax.text', 41: 'ParserSyntax.tokens'}[line]
    return symbol


def hashes(root, anchors):
    files = {a['file'] for a in anchors} | {
        'src/stdx/crypto/digest/native.cj', 'src/stdx/syntax/native/ParserSyntax.h',
        'src/stdx/syntax/native/ParserSyntaxImpl.h',
    }
    return {name: sc.digest(root / name) for name in sorted(files)}


def validate(root, data):
    anchors = data['anchors']
    expected = data['pinned']
    actual = hashes(root, anchors)
    if actual not in (expected, expected | data['integration']):
        raise ValueError('unreviewed stdx snapshot')
    updated = actual != expected
    files = {}
    seen = set()
    for a in anchors:
        file = a['file']
        if file not in files:
            files[file] = sc.extract_symbols((root / file).read_text(), native=not file.endswith('.cj'))
        line = a.get('integration_line', a['line']) if updated else a['line']
        rows, _ = sc.resolve(files[file], a['symbol'], {line})
        if (a['repo'] != 'stdx' or len(rows) != 1 or not rows[0]['has_body']
                or rows[0]['signature'] != a['signature'] or rows[0]['column'] != a['column']
                or (not updated and rows[0]['branches'] != a['branches'])
                or a['model'] != model_id(file, a['symbol'], a['line']) or a['model'] in seen):
            raise ValueError(f"body drift: {file}:{line} {a['symbol']}")
        seen.add(a['model'])
    if len(seen) != 61 or sum(a['branches'] for a in anchors) != 80:
        raise ValueError('incomplete body inventory')
    return updated


def inventory(tsv, pinned, integration):
    anchors = []
    with tsv.open(newline='') as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            if row['body'] != 'True':
                continue
            file, name, line = row['file'], row['qualified'], int(row['line'])
            anchor = dict(repo=sc.ALIASES[row['repo']], file=file, line=line, column=int(row['column']),
                          symbol=name, signature=row['signature'], branches=int(row['branches']),
                          model=model_id(file, name, line))
            rows = sc.extract_symbols((integration / file).read_text(), native=not file.endswith('.cj'))
            match, = [s for s in rows if s['qualified'] == name and s['signature'] == row['signature']]
            if match['line'] != line:
                anchor['integration_line'] = match['line']
            anchors.append(anchor)
    base = hashes(pinned, anchors)
    changes = {k: v for k, v in hashes(integration, anchors).items() if v != base[k]}
    data = dict(anchors=anchors, pinned=base, integration=changes)
    validate(pinned, data)
    validate(integration, data)
    return data


if __name__ == '__main__':
    MANIFEST.write_text(json.dumps(inventory(*map(Path, sys.argv[1:])), indent=2) + '\n')
