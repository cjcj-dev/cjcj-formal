#!/usr/bin/env python3
"""Exhaustive BFS checker for LexParseProgress.tla and CjoFlatbuffersImport.tla.

PASS/COVER  fixed protocol, constants read from the .cfg files
NEG         one guard removed; the named invariant must fail
PORT        small ports of source functions run on every small input
FIND        production setting; reported, never affects the exit code
"""
import argparse
import itertools
import json
import os
import re
import struct
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
FAILED = []


def check(ok, text):
    print(("[PASS] " if ok else "[FAIL] ") + text)
    if not ok:
        FAILED.append(text)


def explore(init, succ, invs, cover=None):
    """Return (states, violated invariant or None, trace, witnesses reached)."""
    parent, queue, seen = {}, deque(), set()

    def visit(s, prev):
        if s in parent:
            return None
        parent[s] = prev
        queue.append(s)
        for name, pred in (cover or {}).items():
            if name not in seen and pred(s):
                seen.add(name)
        return next((n for n, inv in invs.items() if not inv(s)), None)

    def trace(s):
        out = []
        while s is not None:
            out.append(s)
            s = parent[s]
        return out[::-1]

    for s in init:
        bad = visit(s, None)
        if bad:
            return len(parent), bad, trace(s), seen
    while queue:
        s = queue.popleft()
        for t in succ(s):
            bad = visit(t, s)
            if bad:
                return len(parent), bad, trace(t), seen
    return len(parent), None, [], seen


# ---------------------------------------------------------------- LexParseProgress
CHARS = ("CO", "CC", "Q", "MQ", "RO", "RQ", "IO", "LB", "RB", "NL", "BAD", "X")
CTXS = ("cmt", "raw", "str", "mls", "hole", "brace")
TOKS = ("decl", "other", "lp", "rp", "lb", "rb", "nl")
LEX_VARS = ("mode", "cursor", "prevCursor", "stack", "opens", "closes", "err", "done",
            "underflow", "stall", "la", "phase", "dead")


def unwind(s):
    while s and s[-1] != "mls":
        s = s[:-1]
    return s


def allow_nl(s):
    return next((c == "mls" for c in reversed(s) if c in ("str", "mls")), True)


def effect(t, c, pop_guard):
    if c == "BAD":
        return "bad"
    if t == "cmt":
        return {"CO": "cmt", "CC": "pop", "NL": "line"}.get(c, "skip")
    if t == "raw":
        return "pop" if c == "RQ" else "skip"
    if t == "mls":
        return {"MQ": "pop", "IO": "hole"}.get(c, "skip")
    if t == "str":
        return {"IO": "hole", "NL": "fail", "Q": "pop", "MQ": "pop", "RO": "pop", "RQ": "pop"}.get(c, "skip")
    e = {"CO": "cmt", "Q": "str", "RQ": "str", "MQ": "mls", "RO": "raw"}.get(c)
    if e:
        return e
    if t in ("hole", "brace"):
        return {"LB": "brace", "IO": "brace", "RB": "pop", "NL": "line"}.get(c, "skip")
    return "pop" if c == "RB" and not pop_guard else "skip"


def lex_model(K):
    N = K["MaxLen"]

    def init():
        yield ("lex", 0, 0, (), 0, 0, False, False, False, 0, "none", "body", False)
        for la in TOKS + ("end",):
            yield ("parse", 0, 0, (), 0, 0, False, False, False, 0, la, "body", False)

    def advance(cur, stall, la):
        """Successors as (cursor, prevCursor, stall, la, dead)."""
        if la == "end":
            return [(cur, cur, stall, la, False)]
        nxt = ("end",) if cur + 1 >= N else TOKS + ("end",)
        return [(cur + 1, cur, 0, n, False) for n in nxt]

    def succ(s):
        mode, cur, _, st, op, cl, err, done, uf, stall, la, ph, dead = s
        if done:
            return
        if mode == "lex":
            if cur < N:
                for c in CHARS:
                    top = st[-1] if st else "base"
                    e = effect(top, c, K["PopGuard"])
                    fail = e == "fail" or (e == "line" and not allow_nl(st) and (not err or top != "cmt"))
                    ns = st + (e,) if e in CTXS else st[:-1] if e == "pop" else unwind(st) if fail else st
                    yield (mode, cur + 1, cur, ns, op + (e in CTXS), cl + (e == "pop"),
                           err or fail or e == "bad", False, uf or (e == "pop" and not st), 0, la, ph, dead)
            if not st:
                yield (mode, cur, cur, st, op, cl, err, True, uf, stall, la, ph, dead)
            elif K["EofGuard"]:
                ns = unwind(st[:-1]) if st[-1] == "mls" else unwind(st)
                yield (mode, cur, cur, ns, op, cl, True, done, uf, stall, la, ph, dead)
            elif stall < 2:
                yield (mode, cur, cur, st, op, cl, err, done, uf, stall + 1, la, ph, dead)
            return

        def adv(st=st, op=op, cl=cl, err=err, done=False, ph=ph):
            return [(mode, c, p, st, op, cl, err, done, uf, sl, n, ph, d)
                    for c, p, sl, n, d in advance(cur, stall, la)]

        def stay(err=err, ph=ph, stall=stall, dead=dead):
            return (mode, cur, cur, st, op, cl, err, False, uf, stall, la, ph, dead)

        if ph == "body":
            if la == "nl":
                yield from adv()
            elif la == "rb":
                yield from adv(done=True)
            elif (K["Watchdog"] and dead) or la == "end":
                if K["LateBroken"]:
                    yield from adv(done=True, err=True)
                elif stall < 2:
                    yield stay(ph="decl", stall=stall + 1, dead=False)
            elif stall < 2:
                yield stay(ph="decl", stall=stall + 1, dead=True)
        elif ph == "decl":
            if la == "decl":
                yield from adv(ph="body")
                yield stay(err=True, ph="body")
            else:
                yield stay(err=True, ph="consume")
        elif not st and la in ("decl", "rb", "end"):
            yield stay(ph="body")
        elif la in ("lp", "lb"):
            yield from adv(st=st + ("rp" if la == "lp" else "rb",), op=op + 1)
        elif st and la in (st[-1], "end"):
            yield from adv(st=st[:-1], cl=cl + 1)
        else:
            yield from adv()

    invs = {
        "TypeOK": lambda s: s[0] in ("lex", "parse") and 0 <= s[1] <= N and 0 <= s[2] <= N and 0 <= s[9] <= 2
        and all(c in (CTXS if s[0] == "lex" else ("rp", "rb")) for c in s[3]),
        "MonotonicCursorProgress": lambda s: s[1] >= s[2] and s[9] <= (0 if s[0] == "lex" else 1),
        "BoundedNestingDepth": lambda s: not s[8] and len(s[3]) <= s[1] and not (s[7] and s[3]),
        "BalancedDelimitersOnValidInput": lambda s: s[0] != "lex" or s[6] or
        (s[4] == s[5] + len(s[3]) and not (s[7] and s[4] != s[5])),
    }
    cover = {
        "nested block comment depth 3": lambda s: s[3][-3:] == ("cmt",) * 3,
        "string inside interpolation inside string": lambda s: s[3][-3:] == ("str", "hole", "str"),
        "comment inside multi-line interpolation": lambda s: s[3][-3:] == ("mls", "hole", "cmt"),
        "valid nested input accepted": lambda s: s[0] == "lex" and s[7] and not s[6] and s[4] >= 3,
        "unterminated input ends cleanly at EOF": lambda s: s[0] == "lex" and s[7] and s[6] and s[4] > s[5],
        "watchdog ends a stuck body before END": lambda s: s[0] == "parse" and s[7] and s[6] and s[1] < N
        and s[2] < s[1] and s[11] == "body",
        "recovery skips nested brackets": lambda s: s[0] == "parse" and len(s[3]) == 2,
        "recovery resynchronises and body closes": lambda s: s[0] == "parse" and s[7] and s[6] and s[4] > 0,
    }
    return list(init()), succ, invs, cover


# ------------------------------------------------------------ CjoFlatbuffersImport
CJO_VARS = ("mode", "edges", "work", "visited", "reach", "k", "steps", "verdict",
            "child", "fstack", "pend", "tabs", "count", "maxRead", "verified", "exported")


def acyclic(n, edges):
    return any(all(r[a - 1] < r[b - 1] for a, b in edges)
               for r in itertools.product(range(n), repeat=n))


def cjo_model(K, buffers=None):
    n, nt = K["NumPkgs"], K["NumTables"]
    pkgs = range(1, n + 1)
    pairs = [(a, b) for a in pkgs for b in pkgs]
    E = frozenset()
    oracle = {}

    def is_acyclic(edges):
        if edges not in oracle:
            oracle[edges] = acyclic(n, edges)
        return oracle[edges]

    def init():
        if buffers is None:
            for bits in range(1 << len(pairs)):
                e = frozenset(p for i, p in enumerate(pairs) if bits >> i & 1)
                yield ("import", e, (1,), E, e, 1, 0, "none", (), (), 0, 0, 0, 0, E, E)
        offs = range(-1, K["MaxOffset"] + 1)
        slots = list(itertools.product(offs, repeat=2))
        for child in buffers or itertools.product(slots, repeat=nt):
            yield ("flat", E, (), E, E, 1, 0, "none", child, (), 1, 0, 0, 0, E, E)

    def succ(s):
        mode, ed, work, vis, reach, k, steps, vd, ch, fs, pend, tabs, cnt, mr, ver, exp = s
        if mode == "import":
            if work and steps <= len(ed) + 1:
                p, rest = work[-1], work[:-1]
                if not (K["VisitedGuard"] and p in vis):
                    rest += tuple(sorted(b for a, b in ed if a == p))
                yield (mode, ed, rest, vis | {p}, reach, k, steps + 1, vd) + s[8:]
            elif not work and k <= n:
                more = reach | {(a, b) for a, b in pairs if (a, k) in reach and (k, b) in reach}
                yield (mode, ed, work, vis, more, k + 1, steps, vd) + s[8:]
            elif not work and vd == "none":
                scc = any(a != b and (b, a) in reach for a, b in reach)
                own = any(a == b for a, b in ed)
                bad = (K["SccCheck"] and scc) or (K["SelfCheck"] and own)
                yield s[:7] + ("reject" if bad else "ok",) + s[8:]
            return
        head = s[:7]
        if vd != "none":
            if not exp and (vd == "ok" or not K["VerifyFirst"]):
                raw = frozenset({1} | {p + 1 + o for p in range(nt) for o in ch[p]})
                yield s[:15] + (ver if K["VerifyFirst"] else raw,)
        elif pend:
            if K["BoundsCheck"] and pend > nt:
                yield head + ("reject",) + s[8:]
                return
            t2, m2 = (tabs + 1) % K["WrapMod"], max(mr, pend)
            if len(fs) + 1 > K["MaxDepth"] or t2 > K["MaxTables"]:
                yield head + ("reject", ch, fs, pend, t2, cnt + 1, m2, ver, exp)
            else:
                yield head + (vd, ch, fs + ((pend, 1),), 0, t2, cnt + 1, m2, ver | {pend}, exp)
        elif fs:
            p, slot = fs[-1]
            if slot > 2:
                yield head + ("ok" if len(fs) == 1 else "none", ch, fs[:-1]) + s[10:]
            elif ch[p - 1][slot - 1] < 0:
                yield head + ("reject",) + s[8:]
            else:
                o = ch[p - 1][slot - 1]
                yield head + (vd, ch, fs[:-1] + ((p, slot + 1),), p + o if o else 0) + s[11:]

    B = K["TableBudget"]
    invs = {
        "TypeOK": lambda s: s[7] in ("none", "ok", "reject") and 0 <= s[11] < K["WrapMod"]
        and len(s[9]) <= K["MaxDepth"] and all(p in pkgs for p in s[3]),
        "NoInfiniteImportCycle": lambda s: s[0] != "import" or (
            s[6] <= len(s[1]) + 1 and (s[7] == "none" or (s[7] == "ok") == is_acyclic(s[1]))),
        "BoundedTableVerification": lambda s: s[12] <= B + 1 and s[13] <= nt
        and not (s[0] == "flat" and s[7] == "ok" and s[12] > B),
        "ExportTableConsistent": lambda s: s[15] <= s[14] and (not s[15] or s[7] == "ok"),
    }
    cover = {
        "transitive import accepted": lambda s: s[7] == "ok" and s[1] >= {(1, 2), (2, 3)},
        "two-package cycle rejected": lambda s: s[7] == "reject" and s[1] == {(1, 2), (2, 1)},
        "three-package cycle rejected": lambda s: s[7] == "reject" and s[1] == {(1, 2), (2, 3), (3, 1)},
        "self import rejected": lambda s: s[7] == "reject" and s[1] == {(1, 1)},
        "table cap rejects an amplified DAG": lambda s: s[7] == "reject" and s[12] == K["MaxTables"] + 1,
        "offset past buffer end rejected": lambda s: s[7] == "reject" and s[10] > nt,
        "shared table verified twice and accepted": lambda s: s[0] == "flat" and s[7] == "ok" and s[12] > len(s[14]),
        "verified declarations exported": lambda s: len(s[15]) == 3,
    }
    return list(init()), succ, invs, cover


# --------------------------------------------------------------------- source ports
def port_comments(maxlen):
    """ScanComment/ScanMultiLineComment on every string over / * newline x."""
    total = 0
    for n in range(maxlen + 1):
        for tail in itertools.product("/*\nx", repeat=n):
            b = "/*" + "".join(tail)
            nxt, level, cur, reads = 2, 1, "*", 0
            while cur != -1 and level > 0:
                def read(nxt):
                    return (b[nxt], nxt + 1) if nxt < len(b) else (-1, nxt)
                cur, nxt = read(nxt)
                reads += 1
                peek = b[nxt] if nxt < len(b) else "\0"
                if cur == "*" and peek == "/":
                    level -= 1
                    _, nxt = read(nxt)
                    cur = "/"
                elif cur == "/" and peek == "*":
                    level += 1
                    _, nxt = read(nxt)
                    cur = "*"
                if reads > len(b):
                    return total, b
            # Independent oracle: leftmost non-overlapping delimiters.
            depth, end = 1, None
            for m in re.finditer(r"/\*|\*/", b[2:]):
                depth += 1 if m.group() == "/*" else -1
                if depth == 0:
                    end = 2 + m.end()
                    break
            if (level == 0) != (end is not None) or nxt != (end or len(b)):
                return total, b
            total += 1
    return total, None


def port_tarjan(n):
    """PackageManager.TarjanForSCC on every self-loop-free graph over n packages."""
    pairs = [(a, b) for a in range(n) for b in range(n) if a != b]
    for bits in range(1 << len(pairs)):
        deps = [[] for _ in range(n)]
        edges = [p for i, p in enumerate(pairs) if bits >> i & 1]
        for a, b in edges:
            deps[a].append(b)
        index, low, on, stack, comps = {}, {}, set(), [], []

        def visit(u):
            index[u] = low[u] = len(index) + 1
            stack.append(u)
            on.add(u)
            for w in deps[u]:
                if w not in index:
                    visit(w)
                    low[u] = min(low[u], low[w])
                elif w in on:
                    low[u] = min(low[u], index[w])
            if low[u] == index[u]:
                comp = []
                while True:
                    v = stack.pop()
                    on.discard(v)
                    comp.append(v)
                    if v == u:
                        break
                comps.append(comp)

        for u in range(n):
            if u not in index:
                visit(u)
        if all(len(c) == 1 for c in comps) != acyclic(n, [(a + 1, b + 1) for a, b in edges]):
            return bits, edges
    return 1 << len(pairs), None


def pattern_dag(levels, fan=2):
    """Bytes of a Pattern chain; each Patterns vector names the next table fan times."""
    buf = bytearray(struct.pack("<8H", 12, 8, 0, 0, 0, 4, 4, 4))
    for _ in range(levels):
        pos = len(buf)
        buf += struct.pack("<iII", pos, 4, fan)
        buf += b"".join(struct.pack("<I", 4 * (fan - i)) for i in range(fan))
    buf += struct.pack("<i", len(buf) - 12)
    return bytes(buf)


def port_verify(buf, max_tables, max_depth=128):
    """verifyTable/verifyElements for the Patterns field. Returns (ok, tables)."""
    n, count, depth = len(buf), 0, 0

    def rd(fmt, pos):
        size = struct.calcsize(fmt)
        if pos < 0 or pos > n - size:
            raise ValueError("out of bounds")
        return struct.unpack_from(fmt, buf, pos)[0]

    def table(pos):
        nonlocal count, depth
        vt = pos - rd("<i", pos)
        depth += 1
        count += 1
        if depth > max_depth or (count & 0xFFFFFFFF) > max_tables:
            raise ValueError("limit")
        slot = rd("<H", vt + 10) if rd("<H", vt) > 10 else 0
        if slot:
            vec = pos + slot + rd("<I", pos + slot)
            for i in range(rd("<I", vec)):
                at = vec + 4 + 4 * i
                table(at + rd("<I", at))
        depth -= 1

    try:
        table(16)
        return True, count
    except ValueError:
        return False, count


# ---------------------------------------------------------------------- consistency
def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse_cfg(name):
    text = read(os.path.join(HERE, name + ".cfg"))
    consts = {k: v == "TRUE" if v in ("TRUE", "FALSE") else int(v)
              for k, v in re.findall(r"^\s+(\w+) = (\w+)\s*$", text, re.M)}
    return consts, re.findall(r"^INVARIANT (\w+)", text, re.M)


def names(keyword, text):
    block = re.search(r"^%s\b(.*?)\n\s*\n" % keyword, text, re.S | re.M).group(1)
    return set(re.findall(r"\w+", re.sub(r"\\\*.*", "", block)))


def check_spec(name, consts, cfg_invs, invs, variables):
    text = read(os.path.join(HERE, name + ".tla"))
    check(names("CONSTANTS", text) == set(consts), name + ": cfg constants match the module")
    check(names("VARIABLES", text) == set(variables), name + ": Python state matches VARIABLES")
    check(set(cfg_invs) == set(invs) and all(re.search(r"^%s ==" % i, text, re.M) for i in invs),
          name + ": invariants match in tla, cfg and Python")


def check_anchors(root):
    data = json.loads(read(os.path.join(HERE, "anchors.json")))
    missing, pkgs, total = [], set(), 0
    for a in data["anchors"]:
        path = os.path.join(root, a["file"])
        text = read(path) if os.path.isfile(path) else ""
        pkgs.add(a["file"].split("/")[1])
        for sym in a["symbols"]:
            total += 1
            if not re.search(r"\b%s\b" % re.escape(sym), text):
                missing.append(a["file"] + ":" + sym)
    check(not missing, "anchors: %d symbols found in source%s" % (total, " missing " + str(missing) if missing else ""))
    check(pkgs >= {"lex", "parse", "modules", "flatbuffers"}, "anchors cover all four packages")


def show(trace, variables, fields):
    idx = [variables.index(f) for f in fields]
    for i, s in enumerate(trace):
        print("    %2d  %s" % (i, "  ".join("%s=%s" % (f, sorted(s[j]) if isinstance(s[j], frozenset) else s[j])
                                           for f, j in zip(fields, idx))))


def find_probe(consts, root):
    v = read(os.path.join(root, "packages/flatbuffers/src/CjoVerifier.cj"))
    r = read(os.path.join(root, "packages/flatbuffers/src/FlatBufferRuntime.cj"))
    present = (re.search(r"func VerifyCjoPackage.*?maxTables = UInt32\.Max", v, re.S)
               and re.search(r"@OverflowWrapping\s+public func VerifyComplexity", r))
    if not present:
        print("[FIND] CJO-TABLE-CAP: source pattern no longer present; re-check this finding")
        return
    amplified = ((1, 1), (1, 1), (0, 0))
    K = dict(consts, WrapMod=8, MaxTables=7)
    init, succ, invs, _ = cjo_model(K, buffers=[amplified])
    _, bad, trace, _ = explore(init, succ, invs)
    print("[FIND] CJO-TABLE-CAP: packages/flatbuffers/src/CjoVerifier.cj VerifyCjoPackage")
    print("    maxTables = UInt32.Max and FlatBufferRuntime.cj VerifyComplexity wraps numTables, so")
    print("    numTables <= maxTables is always true. Offsets only go forward, but tables may be shared:")
    print("    work is fan^depth with depth <= 128. Practical hang, not OOB and not literally infinite.")
    print("    Model with MaxTables = WrapMod - 1 violates %s; trace:" % bad)
    show(trace, CJO_VARS, ("fstack", "pend", "tabs", "count", "verdict"))
    print("    Python port of the Patterns path (not the built Cangjie verifier), fan 2:")
    for lv in (4, 8, 12, 16):
        b = pattern_dag(lv)
        print("      %2d levels %5d bytes: %7d tables uncapped, cap 1000 -> %s" % (
            lv, len(b), port_verify(b, 0xFFFFFFFF)[1], port_verify(b, 1000)))
    print("     120 levels %5d bytes: 2^121 - 1 tables (computed, not run)" % len(pattern_dag(120)))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cjcj", default="/tmp/wt_cjcj_integrated", metavar="DIR")
    root = ap.parse_args().cjcj
    suites = (("LexParseProgress", lex_model, LEX_VARS, (
        ("EofGuard", "MonotonicCursorProgress"), ("PopGuard", "BoundedNestingDepth"),
        ("Watchdog", "MonotonicCursorProgress"), ("LateBroken", "MonotonicCursorProgress"))),
        ("CjoFlatbuffersImport", cjo_model, CJO_VARS, (
            ("VisitedGuard", "NoInfiniteImportCycle"), ("SccCheck", "NoInfiniteImportCycle"),
            ("SelfCheck", "NoInfiniteImportCycle"), ("BoundsCheck", "BoundedTableVerification"),
            ("VerifyFirst", "ExportTableConsistent"))))
    for name, model, variables, negs in suites:
        consts, cfg_invs = parse_cfg(name)
        init, succ, invs, cover = model(consts)
        check_spec(name, consts, cfg_invs, invs, variables)
        n, bad, trace, seen = explore(init, succ, invs, cover)
        check(bad is None, "%s: %d states, all invariants hold%s" % (name, n, "" if not bad else "; violated " + bad))
        if bad:
            show(trace, variables, variables)
        for w in cover:
            check(w in seen, "%s cover: %s" % (name, w))
        for const, want in negs:
            init, succ, invs, _ = model(dict(consts, **{const: False}))
            _, bad, trace, _ = explore(init, succ, invs)
            check(bad == want, "%s NEG %s=FALSE violates %s in %d steps" % (name, const, bad, len(trace) - 1))
    n, bad = port_comments(8)
    check(bad is None, "PORT ScanMultiLineComment matches oracle on %d inputs%s" % (n, "" if bad is None else repr(bad)))
    n, bad = port_tarjan(4)
    check(bad is None, "PORT TarjanForSCC finds exactly the cyclic graphs among %d" % n)
    check(port_verify(pattern_dag(12), 1000) == (False, 1001), "PORT finite maxTables stops an amplified buffer")
    check_anchors(root)
    find_probe(parse_cfg("CjoFlatbuffersImport")[0], root)
    print("RESULT: %s" % ("FAIL (%d)" % len(FAILED) if FAILED else "PASS"))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
