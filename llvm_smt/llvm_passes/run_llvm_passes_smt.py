#!/usr/bin/env python3
"""Refinement proofs for the cjcj-llvm GC barrier, GC bitmap, stack map and stack pointer passes.

The .ll files are the single source of truth: this script parses every @src*/@tgt* pair and proves
that @tgt refines @src at full width. Pairs whose suffix starts with "_neg" are negative controls
and must have a counterexample; "_neg_find" pairs describe defects present in the audited source.

Backends:
  z3      when the Python module is installed
  python  otherwise: an exact BDD bit-blaster with no dependencies
Every counterexample is replayed with a separate integer interpreter, which also cross-checks each
pair on boundary and random inputs.

Also run: exhaustive models of the bitmap walk, the stack slot encoder and the liveness worklist,
llvm-as on each file, a source-anchor check, and alive-tv when installed.

The proofs cover models of the C++ code, not the C++ code itself. The anchor check only shows that
the modelled statements are still present.

exit: 0 on pass, 1 on failure
"""
import argparse
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- IR subset parser

DEFINE = re.compile(r"define (i\d+) @(\w+)\(([^)]*(?:\(\d+\)[^)]*)*)\) \{$")
PATTERNS = (
    ("icmp", re.compile(r"%(\w+) = icmp (\w+) i(\d+) (\S+), (\S+)$")),
    ("select", re.compile(r"%(\w+) = select i1 (\S+), i(\d+) (\S+), i\d+ (\S+)$")),
    ("cast", re.compile(r"%(\w+) = (zext|trunc) i(\d+) (\S+) to i(\d+)$")),
    ("bin", re.compile(r"%(\w+) = (add|sub|mul|udiv|and|or|xor|shl|lshr) i(\d+) (\S+), (\S+)$")),
    ("assume", re.compile(r"call void @llvm\.assume\(i1 (\S+)\)$")),
    ("ret", re.compile(r"ret i(\d+) (\S+)$")),
)


def parse(path):
    funcs, cur = {}, None
    for no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line or line.startswith("declare "):
            continue
        if cur is None:
            m = DEFINE.match(line)
            if not m:
                raise ValueError(f"{path.name}:{no}: unsupported IR: {line}")
            args = []
            for a in filter(None, (x.strip() for x in m.group(3).split(", "))):
                ty, name = a.rsplit(" %", 1)
                args.append((name, 0 if ty.startswith("ptr") else int(ty[1:])))
            cur = funcs[m.group(2)] = {"args": args, "body": []}
        elif line == "}":
            cur = None
        else:
            for kind, rx in PATTERNS:
                m = rx.match(line)
                if m:
                    cur["body"].append((kind, m.groups()))
                    break
            else:
                raise ValueError(f"{path.name}:{no}: unsupported IR: {line}")
    return funcs


# ---------------------------------------------------------------- value domains

class Ints:
    """Concrete domain: plain Python integers."""
    true, false = True, False

    def const(self, v, w): return v & ((1 << w) - 1)
    def bnot(self, a): return not a
    def band(self, a, b): return a and b
    def bor(self, a, b): return a or b
    def to_bool(self, v): return bool(v)
    def from_bool(self, b): return int(b)
    def ite(self, c, a, b, w): return a if c else b
    def zext(self, a, w, n): return a
    def trunc(self, a, w, n): return a & ((1 << n) - 1)

    def bin(self, op, a, b, w, log2=None):
        if op == "udiv":
            return a // b if b else 0
        if op in ("shl", "lshr"):
            return 0 if b >= w else ((a << b) if op == "shl" else (a >> b)) & ((1 << w) - 1)
        r = {"add": a + b, "sub": a - b, "mul": a * b, "and": a & b, "or": a | b, "xor": a ^ b}[op]
        return r & ((1 << w) - 1)

    def icmp(self, p, a, b, w):
        if p[0] == "s":
            a, b = (x - (1 << w) if x >> (w - 1) else x for x in (a, b))
        return {"eq": a == b, "ne": a != b, "lt": a < b, "le": a <= b, "gt": a > b, "ge": a >= b}[
            p if p in ("eq", "ne") else p[1:]]


class Z3:
    def __init__(self, z3):
        self.z3 = z3
        self.true, self.false = z3.BoolVal(True), z3.BoolVal(False)

    def inputs(self, args): return {n: self.z3.BitVec(n, w or 64) for n, w in args}
    def const(self, v, w): return self.z3.BitVecVal(v, w)
    def bnot(self, a): return self.z3.Not(a)
    def band(self, a, b): return self.z3.And(a, b)
    def bor(self, a, b): return self.z3.Or(a, b)
    def to_bool(self, v): return v == 1
    def from_bool(self, b): return self.z3.If(b, self.z3.BitVecVal(1, 1), self.z3.BitVecVal(0, 1))
    def ite(self, c, a, b, w): return self.z3.If(c, a, b)
    def zext(self, a, w, n): return self.z3.ZeroExt(n - w, a)
    def trunc(self, a, w, n): return self.z3.Extract(n - 1, 0, a)

    def bin(self, op, a, b, w, log2=None):
        z = self.z3
        if log2 is not None:
            return a << log2 if op == "mul" else z.LShR(a, log2)
        return {"add": lambda: a + b, "sub": lambda: a - b, "mul": lambda: a * b, "udiv": lambda: z.UDiv(a, b),
                "and": lambda: a & b, "or": lambda: a | b, "xor": lambda: a ^ b, "shl": lambda: a << b,
                "lshr": lambda: z.LShR(a, b)}[op]()

    def icmp(self, p, a, b, w):
        z = self.z3
        return {"eq": lambda: a == b, "ne": lambda: a != b, "ult": lambda: z.ULT(a, b), "ule": lambda: z.ULE(a, b),
                "ugt": lambda: z.UGT(a, b), "uge": lambda: z.UGE(a, b), "slt": lambda: a < b, "sle": lambda: a <= b,
                "sgt": lambda: a > b, "sge": lambda: a >= b}[p]()

    def solve(self, cond, inputs):
        s = self.z3.Solver()
        s.set("timeout", 60000)
        s.add(cond)
        r = s.check()
        if r == self.z3.unknown:
            raise RuntimeError("z3 returned unknown")
        if r == self.z3.unsat:
            return None
        m = s.model()
        return {n: m.eval(v, model_completion=True).as_long() for n, v in inputs.items()}


class Bdd:
    """Exact bit-blaster over reduced ordered BDDs. Words are LSB-first lists of nodes.

    Narrow inputs come first in the variable order, then the wide ones interleaved by bit,
    so adders, comparisons and shifts stay small at 64 bits.
    """
    LIMIT = 4_000_000

    def __init__(self):
        self.nodes = [(1 << 30, 0, 0), (1 << 30, 1, 1)]
        self.unique, self.memo = {}, {}
        self.true, self.false = 1, 0

    def mk(self, v, lo, hi):
        if lo == hi:
            return lo
        key = (v, lo, hi)
        n = self.unique.get(key)
        if n is None:
            n = self.unique[key] = len(self.nodes)
            self.nodes.append(key)
            if n > self.LIMIT:
                raise RuntimeError("BDD node limit exceeded")
        return n

    def ite1(self, c, a, b):
        if c == 1 or a == b:
            return a
        if c == 0:
            return b
        if a == 1 and b == 0:
            return c
        key = (c, a, b)
        r = self.memo.get(key)
        if r is None:
            nc, na, nb = self.nodes[c], self.nodes[a], self.nodes[b]
            v = min(nc[0], na[0], nb[0])
            c0, c1 = nc[1:] if nc[0] == v else (c, c)
            a0, a1 = na[1:] if na[0] == v else (a, a)
            b0, b1 = nb[1:] if nb[0] == v else (b, b)
            r = self.memo[key] = self.mk(v, self.ite1(c0, a0, b0), self.ite1(c1, a1, b1))
        return r

    def inputs(self, args):
        self.order = sorted((((w or 64) > 16, bit, i) for i, (_, w) in enumerate(args) for bit in range(w or 64)))
        index = {(i, bit): n for n, (_, bit, i) in enumerate(self.order)}
        return {name: [self.mk(index[i, b], 0, 1) for b in range(w or 64)] for i, (name, w) in enumerate(args)}

    def bnot(self, a): return self.ite1(a, 0, 1)
    def band(self, a, b): return self.ite1(a, b, 0)
    def bor(self, a, b): return self.ite1(a, 1, b)
    def bxor(self, a, b): return self.ite1(a, self.bnot(b), b)
    def const(self, v, w): return [(v >> i) & 1 for i in range(w)]
    def to_bool(self, v): return v[0]
    def from_bool(self, b): return [b]
    def ite(self, c, a, b, w): return [self.ite1(c, x, y) for x, y in zip(a, b)]
    def zext(self, a, w, n): return a + [0] * (n - w)
    def trunc(self, a, w, n): return a[:n]

    def add(self, a, b, carry):
        out = []
        for x, y in zip(a, b):
            t = self.bxor(x, y)
            out.append(self.bxor(t, carry))
            carry = self.ite1(t, carry, x)
        return out, carry

    def shift(self, a, amt, w, left):
        for i, s in enumerate(amt):
            d = 1 << i
            if d >= w:
                moved = [0] * w
            else:
                moved = [0] * d + a[:w - d] if left else a[d:] + [0] * d
            a = self.ite(s, moved, a, w)
        return a

    def bin(self, op, a, b, w, log2=None):
        if log2 is not None:
            return self.shift(a, log2, w, op == "mul")
        if op == "add":
            return self.add(a, b, 0)[0]
        if op == "sub":
            return self.add(a, [self.bnot(x) for x in b], 1)[0]
        if op in ("shl", "lshr"):
            return self.shift(a, b, w, op == "shl")
        if op in ("and", "or", "xor"):
            f = {"and": self.band, "or": self.bor, "xor": self.bxor}[op]
            return [f(x, y) for x, y in zip(a, b)]
        raise RuntimeError(f"python backend supports {op} only by a power of two (shl 1, k)")

    def icmp(self, p, a, b, w):
        if p in ("eq", "ne"):
            r = 1
            for x, y in zip(reversed(a), reversed(b)):
                r = self.band(r, self.bnot(self.bxor(x, y)))
            return r if p == "eq" else self.bnot(r)
        if p[0] == "s":  # flip sign bits to reuse the unsigned order
            a, b = a[:-1] + [self.bnot(a[-1])], b[:-1] + [self.bnot(b[-1])]
        if p[1:] in ("gt", "le"):
            a, b = b, a
        lt = self.bnot(self.add(a, [self.bnot(x) for x in b], 1)[1])
        return lt if p[1:] in ("lt", "gt") else self.bnot(lt)

    def solve(self, cond, inputs):
        if cond == 0:
            return None
        env, n = dict.fromkeys(inputs, 0), cond
        names = list(inputs)
        while n > 1:
            v, lo, hi = self.nodes[n]
            _, bit, i = self.order[v]
            if lo == 0:
                env[names[i]] |= 1 << bit
                n = hi
            else:
                n = lo
        return env


# ---------------------------------------------------------------- evaluation

def evaluate(fn, dom, inputs):
    """Return (result, poison, ub, result width)."""
    env = {n: (v, dom.false) for n, v in inputs.items()}
    log2, ub = {}, dom.false

    def val(tok, w):
        if tok[0] == "%":
            return env[tok[1:]]
        return dom.const({"true": 1, "false": 0}[tok] if tok in ("true", "false") else int(tok), w), dom.false

    for kind, g in fn["body"]:
        if kind == "bin":
            name, op, w, x, y = g[0], g[1], int(g[2]), g[3], g[4]
            (a, pa), (b, pb) = val(x, w), val(y, w)
            poison = dom.bor(pa, pb)
            if op in ("shl", "lshr"):
                poison = dom.bor(poison, dom.icmp("uge", b, dom.const(w, w), w))
                if op == "shl" and x == "1":
                    log2["%" + name] = b
            if op in ("udiv", "mul") and y.isdigit() and bin(int(y)).count("1") == 1:
                log2[y] = dom.const(int(y).bit_length() - 1, w)
            if op == "udiv":
                ub = dom.bor(ub, dom.bor(pb, dom.icmp("eq", b, dom.const(0, w), w)))
            # x / (1 << k) and x * (1 << k) are exactly shifts for k < w; k >= w is poison above.
            env[name] = dom.bin(op, a, b, w, log2.get(y) if op in ("udiv", "mul") else None), poison
        elif kind == "icmp":
            w = int(g[2])
            (a, pa), (b, pb) = val(g[3], w), val(g[4], w)
            env[g[0]] = dom.from_bool(dom.icmp(g[1], a, b, w)), dom.bor(pa, pb)
        elif kind == "select":
            w = int(g[2])
            (c, pc), (a, pa), (b, pb) = val(g[1], 1), val(g[3], w), val(g[4], w)
            c = dom.to_bool(c)
            env[g[0]] = dom.ite(c, a, b, w), dom.bor(pc, dom.bor(dom.band(c, pa), dom.band(dom.bnot(c), pb)))
        elif kind == "cast":
            (a, pa), w, n = val(g[3], int(g[2])), int(g[2]), int(g[4])
            env[g[0]] = (dom.zext if g[1] == "zext" else dom.trunc)(a, w, n), pa
        elif kind == "assume":
            c, pc = val(g[0], 1)
            ub = dom.bor(ub, dom.bor(pc, dom.bnot(dom.to_bool(c))))
        else:
            v, p = val(g[1], int(g[0]))
            return v, p, ub, int(g[0])
    raise ValueError("missing ret")


def violation(src, tgt, dom, inputs):
    """Condition under which tgt does not refine src."""
    sv, sp, su, w = evaluate(src, dom, inputs)
    tv, tp, tu, _ = evaluate(tgt, dom, inputs)
    bad = dom.bor(tu, dom.bor(tp, dom.icmp("ne", sv, tv, w)))
    return dom.band(dom.bnot(dom.bor(su, sp)), bad)


def samples(args, rng, count):
    def one(w):
        edge = rng.randrange(w + 1)
        return rng.choice((0, 1, (1 << w) - 1, (1 << edge) + rng.randrange(-2, 3), rng.getrandbits(w),
                           rng.randrange(70), -(1 << edge) + rng.randrange(-2, 3))) & ((1 << w) - 1)
    for _ in range(count):
        yield {n: one(w or 64) for n, w in args}


# ---------------------------------------------------------------- checks

class Report:
    def __init__(self):
        self.failures = self.skips = self.passes = 0

    def add(self, status, msg):
        self.failures += status == "FAIL"
        self.skips += status == "SKIP"
        self.passes += status == "PASS"
        print(f"  [{status}] {msg}", flush=True)


def check_pairs(rep, path, z3):
    funcs = parse(path)
    suffixes = [n[3:] for n in funcs if n.startswith("src")]
    if {f"{p}{s}" for s in suffixes for p in ("src", "tgt")} != set(funcs) or "" not in suffixes:
        rep.add("FAIL", f"{path.name}: functions do not form @src*/@tgt* pairs")
        return funcs
    if not any(s.startswith("_neg") for s in suffixes):
        rep.add("FAIL", f"{path.name}: no negative control")
    for s in suffixes:
        src, tgt = funcs["src" + s], funcs["tgt" + s]
        label, negative = f"@src{s} -> @tgt{s}", s.startswith("_neg")
        if src["args"] != tgt["args"]:
            rep.add("FAIL", f"{label}: signatures differ")
            continue
        start = time.monotonic()
        dom = Z3(z3) if z3 else Bdd()
        inputs = dom.inputs(src["args"])
        try:
            cex = dom.solve(violation(src, tgt, dom, inputs), inputs)
        except RuntimeError as e:
            rep.add("FAIL", f"{label}: {e}")
            continue
        took = f"{time.monotonic() - start:.2f}s"
        ints = Ints()
        if cex is None:
            hit = next((e for e in samples(src["args"], random.Random(1), 20000) if violation(src, tgt, ints, e)), None)
            if hit:
                rep.add("FAIL", f"{label}: solver says proved but {hit} is a counterexample")
            elif negative:
                rep.add("FAIL", f"{label}: negative control has no counterexample")
            else:
                rep.add("PASS", f"{label}: proved for all inputs ({took})")
            continue
        shown = ", ".join(f"{n}=0x{v:x}" for n, v in cex.items())
        if not violation(src, tgt, ints, cex):
            rep.add("FAIL", f"{label}: counterexample did not replay: {shown}")
        elif negative:
            rep.add("PASS", f"{label}: negative control refuted, {shown} ({took})")
        else:
            rep.add("FAIL", f"{label}: counterexample {shown}")
    return funcs


def check_anchors(rep, roots, require):
    for a in json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))["anchors"]:
        path = roots[a["repo"]] / a["file"]
        if not path.is_file():
            rep.add("FAIL" if require else "SKIP", f"anchor {a['case']}: source not available: {path}")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        missing = [s for s in a["symbols"] if s not in text]
        if missing:
            rep.add("FAIL", f"anchor {a['case']}: {a['file']} no longer contains {missing}")
        else:
            rep.add("PASS", f"anchor {a['case']}: {a['file']} ({len(a['symbols'])} symbols)")


def check_alive(rep, path, funcs, alive, require):
    if not alive:
        return
    for s in (n[3:] for n in funcs if n.startswith("src")):
        p = subprocess.run([alive, "--smt-to=20000", f"--src-fn=src{s}", f"--tgt-fn=tgt{s}", str(path)],
                           text=True, capture_output=True, timeout=180)
        out = p.stdout + p.stderr
        correct = "Transformation seems to be correct!" in out
        refuted = "Transformation doesn't verify!" in out
        if not (correct or refuted):
            rep.add("FAIL" if require else "SKIP", f"alive-tv {path.stem}{s}: inconclusive")
        else:
            rep.add("PASS" if refuted == s.startswith("_neg") else "FAIL",
                    f"alive-tv {path.stem}{s}: {'refuted' if refuted else 'correct'}")


# --------------------------------------------------------------- exhaustive models of the C++ loops

REF = "ref"
SCALARS = {"i8": 1, "i32": 4, "i64": 8, REF: 8}


def layout(ty):
    """(size, alignment, field offsets), following DataLayout for non-packed types."""
    if isinstance(ty, str):
        return SCALARS[ty], SCALARS[ty], []
    if ty[0] == "array":
        size, align, _ = layout(ty[2])
        return size * ty[1], align, [size * i for i in range(ty[1])]
    end, align, offsets = 0, 1, []
    for field in ty[1]:
        fsize, falign, _ = layout(field)
        end = -(-end // falign) * falign
        offsets.append(end)
        end, align = end + fsize, max(align, falign)
    return -(-end // align) * align, align, offsets


def fill_bitmap(ty, base, bits):
    """insertNonArrayTypeGCInfo / insertArrayTypeGCInfo / fillBMInfo."""
    if ty == REF:
        assert base % 8 == 0
        bits[base // 8] = 1
    elif not isinstance(ty, str):
        fields = [ty[2]] * ty[1] if ty[0] == "array" else ty[1]
        for field, off in zip(fields, layout(ty)[2]):
            fill_bitmap(field, base + off, bits)


def paint(ty):
    """Independent oracle: the memory image, one character per byte ('R' starts a reference)."""
    if isinstance(ty, str):
        return "Rrrrrrrr" if ty == REF else "." * SCALARS[ty]
    if ty[0] == "array":
        return paint(ty[2]) * ty[1]
    image = ""
    for field in ty[1]:
        while len(image) % layout(field)[1]:
            image += "_"
        image += paint(field)
    while len(image) % layout(ty)[1]:
        image += "_"
    return image


def encode_bitmap(bits):
    """insertBitMapU64 below 64 slots, insertBitMapGV otherwise."""
    if len(bits) < 64:
        return sum(1 << i for i, b in enumerate(bits) if b) | 1 << 63
    body = bytearray(-(-len(bits) // 8))
    for i, b in enumerate(bits):
        body[i // 8] |= b << (i % 8)
    return bytes(body)


def decode_bitmap(code, slots):
    if isinstance(code, int):
        assert code >> 63 == 1
        return [code >> i & 1 for i in range(slots)]
    return [code[i // 8] >> (i % 8) & 1 for i in range(slots)]


def bitmap_errors(types):
    bad = 0
    for ty in types:
        image = paint(ty)
        bits = [0] * ((len(image) + 7) // 8)
        fill_bitmap(ty, 0, bits)
        want = [int(image[8 * i:8 * i + 1] == "R") for i in range(len(bits))]
        assert image.count("R") == sum(want) and len(image) == layout(ty)[0]
        bad += decode_bitmap(encode_bitmap(bits), len(bits)) != want
    return bad


def check_bitmap_model(rep):
    leaves = list(SCALARS)
    flat = [("struct", f) for n in (1, 2, 3) for f in itertools.product(leaves, repeat=n)]
    inner = leaves + flat[:20] + [("array", n, t) for n in (0, 1, 3) for t in leaves + flat[:20]]
    nested = [("struct", f) for f in itertools.product(inner, repeat=2)]
    edge = [("array", n, t) for n in range(60, 70) for t in (REF, ("struct", ("i8", REF)), ("struct", (REF, "i32")))]
    types = flat + nested + edge
    bad = bitmap_errors(types)
    rep.add("FAIL" if bad else "PASS", f"bitmap walk: {len(types)} struct/array layouts, {bad} with a missed or false slot")


def min_bytes(value):
    return next(n for n in (1, 2, 4) if -(1 << 8 * n - 1) <= value < 1 << 8 * n - 1)


def check_stack_slot_model(rep):
    """calculateStackSlots plus the signed BaseOffset field, over every set of up to 3 slots."""
    count = bad = 0
    near = range(-72, 73, 8)
    wide = (-32776, -32768, -1032, -520, -512, -136, -128, -8, 0, 120, 128, 32760, 32768)
    for pool in (near, wide):
        for n in (1, 2, 3):
            for offsets in itertools.combinations(pool, n):
                base = max(offsets)
                words = [0] * ((base - min(offsets)) // 8 // 64 + 1)
                for off in offsets:
                    index = (base - off) // 8
                    words[index // 64] |= 1 << (index % 64)
                width = min_bytes(base)
                read = int.from_bytes(base.to_bytes(width, "little", signed=True), "little", signed=True)
                got = {read - 8 * (64 * w + b) for w, word in enumerate(words) for b in range(64) if word >> b & 1}
                count += 1
                bad += got != set(offsets)
    rep.add("FAIL" if bad else "PASS", f"stack slot encoder: {count} slot sets, {bad} decoded incorrectly")


def check_liveness_model(rep):
    """The computeStackLiveness worklist against path search, for one slot on every 3-block CFG."""
    n, count, bad = 3, 0, 0
    for edges in range(1 << n * n):
        succ = [[j for j in range(n) if edges >> (n * i + j) & 1] for i in range(n)]
        for blocks in itertools.product(("", "use", "kill"), repeat=n):
            live_in, work = [False] * n, list(range(n))
            while work:
                b = work.pop()
                out = any(live_in[s] for s in succ[b])
                new = (out and blocks[b] != "kill") or blocks[b] == "use"
                if new != live_in[b]:
                    live_in[b] = new
                    work += [p for p in range(n) if b in succ[p]]
            for start in range(n):
                seen, stack, reach = set(), [start], False
                while stack:
                    b = stack.pop()
                    if b in seen:
                        continue
                    seen.add(b)
                    reach |= blocks[b] == "use"
                    if not blocks[b]:
                        stack += succ[b]
                bad += reach != live_in[start]
            count += 1
    rep.add("FAIL" if bad else "PASS", f"liveness worklist: {count} CFGs, {bad} wrong live-in sets")


# --------------------------------------------------------------------------------- audit findings

STACKMAPS = "llvm/lib/CodeGen/StackMaps.cpp"
FINDINGS = (
    {
        "pair": "_neg_find_deopt_root",
        "function": "StackMaps::parseStatepointOpers",
        "present": lambda body: re.search(r"while \(NumDeoptArgs--\)\s*MOI = parseOperand\(MOI, CSInfo, false\);", body),
        "text": (
            "deopt operands are appended to CSInfo.RefPairs and then read as <base, derived> GC pairs.",
            'IR: gc "cangjie" function, gc.statepoint with [ "deopt"(i64 %x, i64 %y) ] and no gc-live operand',
            "llc -O2: %x (-32(%rbp)) is emitted as a base root and %y (-24(%rbp)) as derived from it",
            'With a single value, [ "deopt"(i64 %x) ], llc aborts: "Base and Derived Ptrs should be paired!"',
            "Not checked: whether cjc ever emits a deopt bundle in a Cangjie function",
        ),
    },
    {
        "pair": "_neg_find_array_alloca",
        "function": "StackMaps::parseAllocaOperand",
        "present": lambda body: "getAllocatedType()" in body and "getArraySize" not in body,
        "text": (
            "the element count of an array alloca is ignored, so only element 0 is reported.",
            "alloca { i64, ptr addrspace(1) }, i32 3: references at -40, -24, -8; recorded [-40]",
            "alloca [3 x { i64, ptr addrspace(1) }]: recorded [-8, -24, -40]",
            "Seen in llc only with the struct-argument entry (0,-1) inserted into the MIR by hand;",
            "not reproduced from unmodified IR, so reachability from cjc is not established",
        ),
    },
)


def function_body(text, name):
    start = re.search(re.escape(name) + r"\([^;{]*\{", text)
    if not start:
        return ""
    end = text.find("\n}", start.end())
    return text[start.end():end]


def check_findings(rep, llvm, pairs):
    path = llvm / STACKMAPS
    if not path.is_file():
        rep.add("SKIP", f"findings: source not available: {path}")
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    for f in FINDINGS:
        body = function_body(text, f["function"])
        if not body or "src" + f["pair"] not in pairs:
            rep.add("FAIL", f"finding {f['pair']}: cannot locate {f['function']} or its .ll pair")
        elif f["present"](body):
            rep.findings += 1
            print(f"  [FIND] {STACKMAPS} {f['function']}: {f['text'][0]}")
            for line in f["text"][1:]:
                print(f"         {line}")
        else:
            rep.add("PASS", f"finding {f['pair']}: the reported code is gone from {f['function']}; retire the pair")


def main():
    ap = argparse.ArgumentParser(description="Verify the cjcj-llvm GC and stack map pass models.")
    ap.add_argument("--llvm", type=Path, default=Path("/root/cj_build/wt_cjcj_llvm_009"), help="cjcj-llvm checkout")
    ap.add_argument("--no-z3", action="store_true", help="force the pure-Python backend")
    ap.add_argument("--require-alive2", action="store_true", help="fail if alive-tv is missing or inconclusive")
    ap.add_argument("--require-llvm-as", action="store_true", help="fail if llvm-as is missing")
    ap.add_argument("--require-sources", action="store_true", help="fail if an anchored source file is missing")
    args = ap.parse_args()
    sys.setrecursionlimit(10000)

    z3 = None
    if not args.no_z3:
        try:
            import z3
        except ImportError:
            pass
    llvm_as = os.environ.get("LLVM_AS") or shutil.which("llvm-as")
    alive = os.environ.get("ALIVE_TV") or shutil.which("alive-tv")
    print("cjcj-llvm GC barrier / bitmap / stack map / stack pointer proofs")
    print(f"  backend : {'z3 ' + z3.get_version_string() if z3 else 'python (exact BDD bit-blaster)'}")
    print(f"  llvm-as : {llvm_as or 'not found'}")
    print(f"  alive-tv: {alive or 'not found'}")

    rep = Report()
    rep.findings = 0
    for tool, path, required in (("llvm-as", llvm_as, args.require_llvm_as), ("alive-tv", alive, args.require_alive2)):
        if not path:
            rep.add("FAIL" if required else "SKIP", f"{tool} not found")
    files, pairs = sorted(HERE.glob("*.ll")), set()
    for path in files:
        print(f"== {path.name}")
        if llvm_as:
            p = subprocess.run([llvm_as, "-o", os.devnull, str(path)], text=True, capture_output=True)
            rep.add("FAIL" if p.returncode else "PASS", f"llvm-as {p.stderr.strip()}".strip())
        funcs = check_pairs(rep, path, z3)
        pairs |= set(funcs)
        check_alive(rep, path, funcs, alive, args.require_alive2)

    print("== exhaustive models")
    check_bitmap_model(rep)
    check_stack_slot_model(rep)
    check_liveness_model(rep)

    print("== source anchors")
    cases = {a["case"] for a in json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))["anchors"]}
    if cases != {p.stem for p in files}:
        rep.add("FAIL", f"anchors.json cases {sorted(cases)} do not match the .ll files")
    check_anchors(rep, {"cjcj-llvm": args.llvm}, args.require_sources)

    print("== audit findings")
    check_findings(rep, args.llvm, pairs)

    print(f"== {'FAIL' if rep.failures else 'PASS'}: {rep.passes} passed, {rep.failures} failed, "
          f"{rep.skips} skipped, {rep.findings} findings")
    return 1 if rep.failures else 0


if __name__ == "__main__":
    sys.exit(main())
