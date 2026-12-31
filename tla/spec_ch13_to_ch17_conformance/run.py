#!/usr/bin/env python3
"""Run from any directory with Python 3, z3-solver and the local compiler/SDK."""
import sys
sys.dont_write_bytecode = True

import hashlib
import json
import re
from pathlib import Path

import z3
from driver import CJC, ROOT, SDK, SPEC
from live import check_live
from models import Suite, check_rules
from machines import check_machines


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def evidence():
    data = json.loads(Path(__file__).with_name('anchors.json').read_text())
    require(data['repo'] == 'cjcj', 'unexpected repository')
    sections = data['sections']
    rules = {}
    spec_present = SPEC.is_dir()
    for key, row in sections.items():
        rules[key] = {}
        if spec_present:
            path = SPEC.parent/row['file']
            lines = path.read_text().splitlines()
            h = row['line']
            require(lines[h-1] == row['heading'] and lines[h-1].startswith('#'), f'{path}:{h} heading')
            for number, text in row['clauses'].items():
                n = int(number)
                require(h < n and not any(s.startswith('#') for s in lines[h:n])
                        and lines[n-1] == text, f'{path}:{n} clause or enclosing heading changed')
                rules[key][n] = lines[n-1]
        else:
            for number, text in row['clauses'].items():
                rules[key][int(number)] = text

    source, linked = {}, set()
    for row in data['anchors']:
        name, start, end = row['symbol'], row['line'], row['end']
        file = ROOT/row['file']
        excerpt = '\n'.join(file.read_text().splitlines()[start-1:end])
        require(row['repo'] == 'cjcj' and name not in source and
                re.match(r'^\s*(?:(?:private|internal|public|static)\s+)*(?:func|let)\s+'
                         + re.escape(name) + r'\b', excerpt), f'{file}:{start} symbol {name}')
        require(hashlib.sha256(excerpt.encode()).hexdigest() == row['sha256'],
                f'{file}:{start}-{end} changed, review the abstraction of {name}')
        source[name] = excerpt
        linked.update(row['rules'])
    require(linked == set(sections), 'incomplete section to compiler mapping')
    print(f"Verified {len(source)} source ranges, {len(rules)} headings, "
          f"{sum(map(len, rules.values()))} clauses. Z3 {z3.get_version_string()}")
    return source, rules


def main():
    sys.stdout.reconfigure(line_buffering=True)
    source, rules = evidence()
    suite = Suite()
    extra_names = check_rules(suite, source, rules)
    check_machines(suite, source)
    require(suite.mutations >= 6 and suite.gaps == {'GAP-1', 'GAP-2'}, 'missing witnesses')
    if CJC.is_file() and SDK.is_dir():
        print('Live compiler checks', flush=True)
        groups, diagnostics, ran = check_live(extra_names, suite.ffi_cases)
        print(f'PASS  {suite.proofs} proofs, {suite.mutations} violated-invariant controls, '
              f'{groups} builds, {diagnostics} checked diagnostics, {ran} executions')
    else:
        print(f'[SKIP] live compiler/SDK unavailable ({CJC}); source anchors, Z3 proofs and state machines verified')
        print(f'PASS  {suite.proofs} proofs, {suite.mutations} violated-invariant controls')
    print('Reproduced GAP-1, GAP-2, EXT-1 and AMB-1. See FINDINGS.md for scope.')


if __name__ == '__main__':
    main()
