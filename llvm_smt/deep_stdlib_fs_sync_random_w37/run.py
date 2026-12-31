#!/usr/bin/env python3
import sys
sys.dont_write_bytecode = True
import time
start = time.monotonic()
import json
import engine as e
import paths, sampling, locks, queues, syntax, database

def run():
    for module in (paths, sampling, locks, queues, syntax, database):
        module.verify()
    n = len(e.anchors)
    if n < 200:
        raise RuntimeError('Incomplete model inventory')
    return n

if __name__ == '__main__':
    n = run()
    for name, current in [('anchors', e.manifest()), ('sources', e.hashes), ('witnesses', e.witnesses)]:
        if current != json.loads((e.HERE / (name + '.json')).read_text()):
            raise RuntimeError(f'{name} differs from reviewed baseline')
    print(f'PASS {e.SUITE}: {n} proofs UNSAT, {n} negative controls caught ({time.monotonic()-start:.3f}s)')
