#!/usr/bin/env python3
import time,sys
start=time.monotonic()
sys.dont_write_bytecode=True
from engine import *

def build():
    import lexical, positions, parsing, mangling, incremental, metadata
    require(len(cases)>=200,len(cases))

if __name__=="__main__":
    build()
    for file,obj in [("anchors.json",manifest),("sources.json",pins)]:
        require(json.loads((HERE/file).read_text())==obj, f"{file} drift")
    replay()
    require(dict(replay_findings())==json.loads((HERE/"witnesses.json").read_text()),"finding drift")
    print(f"PASS {manifest['suite']}: {len(cases)} proofs UNSAT, {len(cases)} negative controls caught ({time.monotonic()-start:.3f}s)")
