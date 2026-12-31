#!/usr/bin/env python3
import sys,time
sys.dont_write_bytecode=True
start=time.monotonic()
from core import *
import locations, diagnostics, macros, structures

if __name__=='__main__':
    for module in (locations,diagnostics,macros,structures):
        module.build()
    path=HERE/'anchors.json'
    pins=HERE/'sources.sha256.json'
    if sys.argv[1:]==['--emit-anchors']:
        pins.write_text(json.dumps(source_ids,indent=2,sort_keys=True)+'\n')
        path.write_text(json.dumps(manifest(),indent=2)+'\n')
    elif json.loads(pins.read_text())!=source_ids:
        raise RuntimeError('source drift outside or inside modeled slices')
    elif json.loads(path.read_text())!=manifest() or len(anchors)<180:
        raise RuntimeError('manifest drift or insufficient proof count')
    print(f'PASS {SUITE}: {len(anchors)} proofs UNSAT, {len(anchors)} negative controls caught ({time.monotonic()-start:.3f}s)')
