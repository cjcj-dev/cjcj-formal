#!/usr/bin/env python3
import sys
sys.dont_write_bytecode=True
from run import *
sys.path.insert(0,str(FORMAL/"scripts"))
import check_source_anchors as check

def validate():
    # Restrict the checker's discovery to this external suite. Run its actual CLI main.
    check.ROOT=HERE
    check.SCAN_DIRS=(".",)
    sys.argv=["check_source_anchors.py","--no-siblings","--require-all","--cjcj",str(ROOT)]
    require(check.main()==0,"check_source_anchors failed")
    data=json.loads((HERE/"anchors.json").read_text())
    matched=set()
    unique=set()
    for repo,f,name,row in sc.entries(data):
        (ref,lines),=sc.references(row)
        key=f.split('/')[1]+"/"+Path(f).stem
        hits,status=sc.resolve(rows(key),ref,lines)
        require(status=="matched" and len(hits)==1 and hits[0]["qualified"]==ref and
                hits[0]["has_body"] and repo=="cjcj" and row["pattern"] in source(key).splitlines()[row["line"]-1],row)
        matched.add(name)
        unique.add((f,row["line"],ref))
    require(len(matched)==len(data["anchors"]), "missing or duplicate model")
    print(f"symbol_coverage.py {len(matched)} matched, {len(unique)} distinct declarations, 0 ambiguous, 0 line_mismatch, 0 unresolved")

if __name__=="__main__":
    validate()
