"""Replay one SAT witness, UNSAT proof, and SAT control per stdx body."""
from itertools import chain
import json

from inventory import MANIFEST, validate
from native import native
from paired_smt import source_root
from records import records
from tls import tls
from x509 import x509


def contracts(updated, anchors):
    models = list(chain(records(), native(updated), tls(updated), x509(updated)))
    by_name = {model.name: model for model in models}
    if len(models) != len(by_name) or by_name.keys() != {a['model'] for a in anchors}:
        raise ValueError('expected one contract per source body')
    return [by_name[a['model']] for a in anchors]


def main():
    data = json.loads(MANIFEST.read_text())
    updated = validate(source_root('stdx'), data)
    models = contracts(updated, data['anchors'])
    for model in models:
        model.verify()
    print(f"PASS: {len(models)} proof pairs ({'integration' if updated else 'pinned'} stdx)")


if __name__ == '__main__':
    main()
