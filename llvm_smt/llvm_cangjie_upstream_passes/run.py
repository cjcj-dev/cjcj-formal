#!/usr/bin/env python3
"""Wave 25. Check the fork, prove finite-width contracts, test real lowering."""
import json
import os
import re
import resource
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("LLVM_ROOT", os.getenv("CJ_LLVM_SRC", "/root/cj_build/wt_cjcj_llvm_009")))
BIN = Path(os.getenv("CJ_LLVM_BIN", "/root/cj_build/build_wt_cjcj_llvm_009/bin"))
FORMAL = Path(os.getenv("FORMAL_ROOT", str(HERE.parents[1])))
import z3 as z
from probes import exercise


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def previous():
    # Same repository aliases as scripts/check_source_anchors.py.
    def files(node, repo=None):
        if isinstance(node, list):
            for item in node:
                yield from files(item, repo)
        if isinstance(node, dict):
            repo = node.get("repo", node.get("repository", repo))
            if repo in ("llvm", "cjcj-llvm", "cjcj_llvm"):
                if path := node.get("file", node.get("path")):
                    yield path
            for item in node.values():
                yield from files(item, repo)
    return {f for p in FORMAL.rglob("anchors.json") if p.parent != HERE
            for f in files(json.loads(p.read_text()))}


def source_contracts():
    data = json.loads((HERE / "anchors.json").read_text())
    prior = previous()
    require(len(prior) >= 48, "incomplete cjcj-formal baseline")
    have_upstream = (
        (ROOT / ".git").exists()
        and subprocess.run(
            ["git", "--no-optional-locks", "-C", ROOT, "cat-file", "-e", data["upstream"] + "^{commit}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ).returncode == 0
    )
    if have_upstream:
        diff = subprocess.check_output(
            ["git", "--no-optional-locks", "-C", ROOT, "diff", "--no-ext-diff",
             "--no-textconv", "--name-only", data["upstream"], "HEAD", "--",
             "llvm/include", "llvm/lib"], text=True)
        changed = set(diff.splitlines())
    else:
        changed = None
    src = {}
    groups = set()
    symbols = 0
    for a in data["anchors"]:
        f = a["file"]
        require(f not in src and (changed is None or f in changed) and a["repo"] == "cjcj-llvm", f)
        require(a["additional"] == (f not in prior), "baseline changed for " + f)
        raw = (ROOT / f).read_text()
        # Strip comments before testing identifiers or token sequences.
        code = re.sub(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/',
                      lambda m: m[0] if m[0].startswith('"') else ' ', raw, flags=re.S)
        src[f] = code = " ".join(code.split())
        groups.add(a["case"])
        require(a["symbols"] and a["clauses"], f)
        for sym in a["symbols"]:
            require(re.search(r"\b" + re.escape(sym) + r"\b", code), f + " missing " + sym)
            symbols += 1
        for clause in a["clauses"]:
            require(clause in code, f + " changed clause " + clause)
    new = set(src) - prior
    require(len(new) >= 40 and groups == {"managed","preservation","barrier","maps","abi"},
            "incomplete coverage")
    print(f"Source checks passed for {len(src)} changed files, {len(new)} additional "
          f"against {len(prior)} prior files, {symbols} symbols")
    return src


proofs = []
rejected = []


def prove(name, pre, claim, **mutants):
    """Check existence, then validity. Each mutant must violate the same contract."""
    solver = z.Solver()
    solver.set(timeout=15000)
    solver.add(pre)
    require(solver.check() == z.sat, name + " empty or unknown domain")
    status = solver.check(z.Not(claim))
    if status != z.unsat:
        raise ValueError(f"{name} {status} " + str(
            solver.model() if status == z.sat else solver.reason_unknown()))
    proofs.append(name)
    for bug, broken_claim in mutants.items():
        require(solver.check(z.Not(broken_claim)) == z.sat,
                name + " failed to reject " + bug)
        rejected.append(bug)
    print("  UNSAT", name, *(f"[rejected {b}]" for b in mutants))


def number(code, pattern):
    m = re.search(pattern, code)
    require(m is not None, "missing source expression " + pattern)
    return int(m[1])


def managed(src):
    gc = src["llvm/lib/IR/BuiltinGCs.cpp"].split("class CangjieGC :")[1]
    space = number(gc, r"getAddressSpace\(\) == (\d+)")
    td = src["llvm/include/llvm/IR/Intrinsics.td"]
    tspace = number(td, r"class LLVMGCPointerType : LLVMQualPointerType<(\d+)>")
    vspace = number(src["llvm/lib/IR/SafepointIRVerifier.cpp"],
                    r"(\d+) == PT->getAddressSpace")
    a, b = z.BitVecs("as0 as1", 24)
    marked = z.Or(a == space, b == space)
    prove("strategy, intrinsic and nested aggregate AS classification", True,
          z.And((a == space) == (a == tspace), marked == z.Or(a == vspace, b == vspace),
                marked == z.Or(a == 1, b == 1)), omit_field=(marked == (a == 1)))
    base, delta, move = z.BitVecs("base delta move", 64)
    d = base + delta
    new_base = base + move
    def preserves(val):
        return z.And(val - new_base == delta, val == d + move)
    prove("relocating an interior pointer preserves its byte displacement",
          z.And(a == space, move != 0), preserves(new_base + (d - base)),
          stale_integer=preserves(d), lost_offset=preserves(new_base))
    # This models the moving collector obligation that motivates VNCoercion.
    pa, pb, ma, mb = z.BitVecs("pa pb ma mb", 64)
    after = (pa + ma) - (pb + mb)
    prove("relative address check with both inputs relocated",
          True, after == (pa - pb) + (ma - mb),
          hoisted_address=(pa - (pb + mb) == after))
    # Spill decision for the extra poll allowance, independent of ordinary CSR flags.
    cj, x86, linux, outline, o0, optnone = z.Bools("cj x86 linux outline O0 optnone")
    ident, cap = z.BitVecs("id cap", 64)
    sid = number(src["llvm/include/llvm/IR/Statepoint.h"], r"Safepoint = (\d+)")
    spill = z.And(cj, z.Or(o0, optnone))
    skip = z.Or(z.Not(cj), outline, ident != sid, cap == 0)
    dag = z.If(spill, False, z.If(skip, False, z.And(x86, linux)))
    fix = z.And(z.Not(spill), cj, z.Not(outline), cap != 0, ident == 3, x86, linux)
    prove("SelectionDAG and caller-saved fixup poll exception", True, dag == fix,
          ignore_O0=(z.And(z.Not(skip), x86, linux) == fix))
    live, kill, gen = z.BitVecs("out kill gen", 64)
    bit = z.BitVec("slot", 64)
    def member(mask):
        return (mask & (1 << bit)) != 0
    spec = z.Or(member(gen), z.And(member(live), z.Not(member(kill))))
    prove("backward stack root liveness per slot", z.ULT(bit, 64),
          member((live & ~kill) | gen) == spec,
          kill_after_gen=(member((live | gen) & ~kill) == spec))


def barriers(src):
    code = src["llvm/lib/CodeGen/CJBarrierLowering.cpp"]
    shift = number(code, r"ZPointerFixedAddressShift = (\d+)")
    p, good, mask, prev = z.BitVecs("p good mask prev", 64)
    low = (1 << shift) - 1
    colored = (p << shift) | good
    domain = z.And(z.ULE(p, (1 << 48)-1), z.ULE(good, 65535))
    prove("fixed-shift color and logical uncolor including null", domain,
          z.And(z.LShR(colored, shift) == p, colored & low == good),
          signed_shift=(colored >> shift == p), omit_color=(p << shift == colored))
    prove("16-bit previous color suffices for low-bit bad mask", z.ULE(mask, low),
          ((prev & mask) == 0) == (((prev & 65535) & mask) == 0),
          truncate_byte=(((prev & 255) & mask) == (prev & mask)))
    prove("store-good value avoids disjoint load-bad bits",
          z.And(domain, z.ULE(mask, low), good & mask == 0), colored & mask == 0)
    # Derive slot operand numbers independently from wrapper enums and EarlyCSE.
    text = src["llvm/include/llvm/IR/CJIntrinsics.h"]
    wrapper = src["llvm/lib/IR/CJIntrinsics.cpp"].split("Value *getPointerArg(")[1]
    early = src["llvm/lib/Transforms/Scalar/EarlyCSE.cpp"].split("unsigned PointerArg = ")[1].split(";")[0]
    types = ["GCWriteRef", "GCReadRef", "GCWriteStaticRef", "GCReadStaticRef"]
    tags = ["gcwrite_ref", "gcread_ref", "gcwrite_static_ref", "gcread_static_ref"]
    idx = z.Int("intrinsic")
    slots = z.Array("args", z.IntSort(), z.BitVecSort(64))
    def select(indices):
        return z.Sum([z.If(idx == i, v, 0) for i, v in enumerate(indices)])
    offsets = []
    for name, tag in zip(types, tags):
        fields = re.search(r"struct "+name+r" \{ enum \{ ([^}]+)", text)[1].strip().split(", ")
        field = re.search(r"case Intrinsic::cj_"+tag+r": return CI->getArgOperand\("+name+r"::(\w+)\)", wrapper)[1]
        offsets.append(fields.index(field))
    fast = [number(early, "cj_"+t+r" \? (\d+)") for t in tags[:3]] + [number(early, r": (\d+)$")]
    spec = select([2,1,1,0])
    prove("MemoryLocation and EarlyCSE identify the same heap/static slot",
          z.And(idx >= 0, idx < 4),
          z.And(select(offsets) == spec, slots[select(fast)] == slots[spec]),
          owner_as_slot=(slots[select([1,0,1,0])] == slots[spec]))
    # Four arbitrary blocks. Block 0 contains From, 3 contains To. Paths start
    # after From. Re-entering 0 resets the interval. Re-entering 3 scans its tail.
    n = 4
    edge = [[z.Bool(f"e{i}{j}") for j in range(n)] for i in range(n)]
    poll = z.Bools("from_suffix mid1 mid2 to_suffix")
    prefix = z.Bool("to_prefix")
    reach = [z.BoolVal(i == 0) for i in range(n)]
    dirty = [z.BoolVal(False)] * n
    for _ in range(2*n):
        reach, dirty = (
            [z.Or(reach[j], *[z.And(reach[i],edge[i][j]) for i in range(n)]) for j in range(n)],
            [z.And(j != 0,z.Or(dirty[j], *[z.And(edge[i][j], z.Or(
                dirty[i],z.And(reach[i],poll[i]))) for i in range(n)])) for j in range(n)])
    back = [edge[i][3] for i in range(n)]
    for _ in range(n):
        back = [z.Or(back[i], *[z.And(edge[i][j],back[j]) for j in range(1,n)]) for i in range(n)]
    def scan(end):
        return z.Or(prefix, *[z.And(back[i], poll[i]) for i in range(end)])
    spec = z.Or(prefix, dirty[3])
    prove("dominated barrier interval including loops, four reachable blocks",
          z.And(*reach), scan(4) == spec, skip_backedge=(scan(3) == spec))


def maps(src):
    enc = src["llvm/include/llvm/CodeGen/StackMapEncode.h"]
    short = number(enc, r"SingleVarIntMaxValue = (\d+)")
    bits = number(enc, r"SingleVarIntBits = (\d+)")
    x = z.BitVec("varuint",32)
    # 36-bit maximum wire word, low nibble first. Independent decoder uses tag.
    wire = z.ZeroExt(4,x)
    for n in range(1,5):
        wire = z.If(z.UGT(x, short if n == 1 else (1 << (8*(n-1)))-1),
                    (z.ZeroExt(4,x) << bits) | (short+n), wire)
    tag = z.Extract(3,0,wire)
    decoded = z.ZeroExt(28,tag)
    for n in range(1,5):
        decoded = z.If(tag == 11+n,z.ZeroExt(32-8*n,z.Extract(3+8*n,4,wire)),decoded)
    prove("CJ varuint four-bit tag and payload, all uint32", True, decoded == x,
          lose_high_byte=(decoded & 0xffffff == x))
    left, width, value, prior = z.BitVecs("remaining width value prior",64)
    clipped = value & ((1 << width) - 1)
    lo = prior | (clipped << (64-left))
    hi = z.LShR(clipped, left)
    def join(high):
        return z.Concat(high,lo) == (z.ZeroExt(64,prior) |
            (z.ZeroExt(64,clipped) << z.ZeroExt(64,64-left)))
    prove("CJ bit writer crosses a 64-bit buffer boundary",
          z.And(z.UGT(left,0),z.ULT(left,width),z.ULE(width,64),
                z.LShR(prior,64-left)==0), join(hi), lost_carry=join(z.BitVecVal(0,64)))
    base, off, i, j = z.Ints("maxOffset offset i j")
    raw = number(src["llvm/lib/CodeGen/StackMaps.cpp"], r"RawDataWidth = (\d+)")
    k = (base-off)/8
    prove("aligned roots invert uniquely through raw and compressed bit indices",
          z.And(base >= off, base % 8 == 0, off % 8 == 0, base-off < 2**31),
          z.And(base-8*(64*(k/64)+k%64) == off, base-8*(31*(k/raw)+k%raw) == off),
          wrong_stride=(base-4*k == off))
    prove("CJ slot set insertion has no collision",z.And(i>=0,j>=0,i!=j),
          z.Or(i/64!=j/64,i%64!=j%64), single_word=(i%64!=j%64))
    # v3 record header 16 bytes, locations 12 each, 4 bytes before live-outs.
    end = 16 + 12*i
    live_end = ((end+7)/8)*8 + 4 + 4*j
    size = ((live_end+7)/8)*8
    prove("v3 record padding and next record alignment",
          z.And(i>=0,i<65536,j>=0,j<65536),
          z.And(size%8==0, size>=live_end, size-live_end<8, size<2**32),
          unpadded=(live_end%8==0))
    c = z.Bool("managed")
    cursor = z.If(c,3,2)+1
    prove("direct operand cursor consumes optional raw frame index",True,
          cursor == 1+1+1+z.If(c,1,0), leak_frame_index=(cursor==4))
    widths = z.Ints("reg slot line derived")
    r,s,l,d = widths
    total = 2*r+2*s+l+d
    pad = (8-total%8)%8
    prove("six CJ columns preserve byte alignment of next PC",
          z.And(*[z.And(w>=1,w<=32) for w in widths]),
          z.And((total+pad)%8==0,pad<8,s+pad<=64), drop_pad=(total%8==0))


def abi(src):
    word, sp, limit = z.BitVecs("tls sp limit",64)
    x86 = z.Extract(7,0,word) & 1 != 0
    arm = z.Extract(0,0,word) != 0
    prove("inline testb/jne and tbz slow-path predicates", True,
          x86 == arm, test_full_byte=(z.Extract(7,0,word)!=0) == arm)
    prove("return poll ja and inverted b.ls", True, z.UGT(sp,word) == z.Not(z.ULE(sp,word)),
          equality_slow=(z.UGE(sp,word) == z.Not(z.ULE(sp,word))))
    same_half = z.Extract(63,63,sp) == z.Extract(63,63,limit)
    prove("stack guard jbe and inverted b.gt on same-half addresses",
          same_half, z.ULE(sp,limit) == z.Not(sp>limit),
          strict_overflow=(z.ULT(sp,limit) == z.Not(sp>limit)))
    # An actual difference outside that precondition, not an expected mutation.
    q = z.Solver()
    q.add(sp == 2**63, limit == 4096, z.ULE(sp,limit) != z.Not(sp>limit))
    require(q.check()==z.sat, "signed stack guard boundary witness")
    frame, saved, amount, top = z.Ints("frame saved encoded top")
    xpre = z.And(frame>=16,frame<=2**31,frame%16==0,amount%8==0,
                 saved>=0,saved%8==0,amount>=saved,amount<=frame-8)
    retained = frame-(amount-saved)
    aligned = retained + z.If(retained%16!=0,8,0)
    release = frame-aligned
    prove("x86 grow preserves saves, alignment and post-grow SP",
          z.And(xpre,top%16==0),z.And(release>=0,release<=amount-saved,
          (top-frame+release)%16==0,top-aligned-release==top-frame),
          omit_alignment=(retained%16==0))
    size = z.BitVec("frame_size",32)
    prove("Windows recovery flag round trip below 2 GiB",z.ULT(size,2**31),
          ((size | (1<<31)) & 0x7fffffff)==size, clear_bit30=((size|1<<31)&0x3fffffff)==size)
    hi = (amount/(4096*4096))*256
    mid = amount%(4096*4096)/4096
    small = amount%4096
    total = hi*65536 + mid*4096 + small
    apre = z.And(frame>0,frame<2**31,frame%16==0,amount>=0,amount%16==0,
                 amount<=frame,frame-amount<65536,top%16==0)
    prove("AArch64 MOVZ and split SP add/sub, retained frame fits imm16", apre,
          z.And(hi<65536,mid<4096,small<4096,top-frame+total==top-(frame-amount),
                (top-frame+total)%16==0,top-(frame-amount)-total==top-frame),
          omit_large_add=(mid*4096+small==amount))
    table = src["llvm/lib/Target/AArch64/AArch64CallingConvention.td"]
    rules = table.split("def CSR_AArch64_CangjieGC ")[1].split(";")[0]
    ranges = re.findall(r'sequence "X%u", (\d+), (\d+)', rules)
    reg = z.Int("GPR")
    preserved = z.Or(*[z.And(reg>=int(lo),reg<=int(hi)) for lo,hi in ranges])
    prove("AArch64 CJCC X0..X28 excluding X9 scratch",z.And(reg>=0,reg<=28),
          preserved == (reg!=9), clobber_tls=(preserved == z.And(reg!=9,reg!=28)))
    # TLAB bump-pointer fast path: exact non-overflowing unsigned interval check.
    top_p, sz, lim = z.BitVecs("tlab_top tlab_sz tlab_lim", 64)
    new_top = top_p + sz
    exact_fit = z.And(z.ULE(top_p, lim), z.ULE(sz, lim - top_p))
    unsigned_safe = z.And(z.UGE(new_top, top_p), z.ULE(new_top, lim))
    prove("TLAB bump-pointer unsigned no-wrap bounds check", z.ULE(top_p, lim),
          unsigned_safe == exact_fit,
          signed_cmp=(z.Not(new_top > lim) == exact_fit),
          omit_carry=(z.ULE(new_top, lim) == exact_fit))
    # Concrete counterexample witnessing Finding 3 (signed > fails across 2^63).
    tlab_q = z.Solver()
    tlab_q.add(z.ULE(top_p, lim), z.ULT(lim, 2**63),
               z.Not(new_top > lim), z.Not(exact_fit))
    require(tlab_q.check() == z.sat, "TLAB signed comparison counterexample")


if __name__ == "__main__":
    sources = source_contracts()
    for check in (managed, barriers, maps, abi):
        check(sources)
    require(len(set(rejected)) >= 8, "insufficient violated-invariant checks")
    print(f"Z3 {z.get_version_string()} proved {len(proofs)} contracts and rejected "
          f"{len(rejected)} mutants with SAT counterexamples", flush=True)
    if (BIN / "opt").is_file() and (BIN / "llc").is_file():
        n_compiler_neg = exercise(HERE, ROOT, BIN)
        print(f"PASS Wave 25 ({len(proofs)} Z3 proofs, {len(rejected)} Z3 mutants + "
              f"{n_compiler_neg} compiler negative controls rejected; "
              f"known discrepancies tracked separately in FINDINGS.md)")
    else:
        print(f"[SKIP] custom cjcj-llvm binaries not present at {BIN}; Z3 proofs and source anchors verified")
        print(f"PASS Wave 25 ({len(proofs)} Z3 proofs, {len(rejected)} Z3 mutants; "
              f"known discrepancies tracked separately in FINDINGS.md)")
