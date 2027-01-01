"""Z3 witnesses for FINDINGS.md, solved over the live source."""
from paired_smt import check_z3
import re
import z3
import props, run, sem

TABLES = run.ROOT / "packages/utils/src/UnicodeTables.cj"
r = run.BY["IsASCIIIdStart", 372]
f = run.source(r["file"])
terms, units = sem.merged(f.function(r))
c = z3.BitVec("p_c", 64)
s = z3.Optimize()
s.set("timeout", 5000)
s.add(props.T(props.Unit(terms, units["body"]).ret), z3.UGT(c, 0x7F), z3.ULE(c, 0x10FFFF))
for name in ("XID_START_RANGES", "XID_CONTINUE_RANGES"):
    src = open(TABLES, encoding="utf-8").read()
    text = src[src.index("let " + name) :]
    text = re.split(r"\n\s*\]\s*(?:\n|$)", text)[0]
    ns = [int(x.replace("_", ""), 16) for x in re.findall(r"0[xX]([0-9a-fA-F_]+)", text)]
    print(name, len(ns) // 2, "ranges, first", [hex(n) for n in ns[:4]])
    s.add(*[z3.Not(z3.And(z3.UGE(c, a), z3.ULE(c, b))) for a, b in zip(ns[::2], ns[1::2])])
s.minimize(c)
print("IsASCIIIdStart accepts a non-ASCII, non-XID code point:", check_z3(s), hex(s.model()[c].as_long()))
