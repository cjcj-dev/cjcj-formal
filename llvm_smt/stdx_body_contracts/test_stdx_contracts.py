import json
from dataclasses import replace

import pytest
import z3 as z

from inventory import MANIFEST, validate
from paired_smt import source_root
from run import contracts


DATA = json.loads(MANIFEST.read_text())


@pytest.mark.parametrize('updated', [False, True], ids=['pinned', 'integration'])
@pytest.mark.parametrize('index', range(61), ids=[a['model'] for a in DATA['anchors']])
def test_contract(updated, index, revisions):
    revisions[updated][index].verify()


@pytest.fixture(scope='module')
def revisions():
    return [contracts(updated, DATA['anchors']) for updated in (False, True)]


def test_inventory():
    root = source_root('stdx')
    validate(root, DATA)
    changed = dict(DATA, pinned={**DATA['pinned'], 'unknown': ''})
    with pytest.raises(ValueError, match='snapshot'):
        validate(root, changed)
    duplicate = dict(DATA, anchors=DATA['anchors'] + DATA['anchors'][:1])
    with pytest.raises(ValueError, match='drift'):
        validate(root, duplicate)


def test_fail_closed(revisions):
    model = revisions[0][0]
    for field, value in [('domain', False), ('invariant', False), ('mutant_invariant', True)]:
        with pytest.raises(AssertionError):
            replace(model, **{field: z.BoolVal(value)}).verify()
