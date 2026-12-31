#!/usr/bin/env python3
"""Wave 32. Source-pinned local lemmas for stdx and tools. Requires z3-solver."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter

from z3 import (
    And, Bool, Bools, If, Implies, Int, Ints, Not, Or, Solver, Sum,
    sat, unsat, unknown,
)

ROOTS = {
    key: Path(os.environ.get(key.upper() + "_ROOT") or Path(__file__).resolve().parents[3] / name)
    for key, name in (("stdx", "cangjie-stdx"), ("tools", "cjcj-tools"))
}
anchors = {}
source = {}
proved = set()
findings = []


def load_sources():
    manifest = json.loads(Path(__file__).with_name("anchors.json").read_text(encoding="utf-8"))
    locations = set()
    for a in manifest["anchors"]:
        key = a["model"].split("_")[0]
        loc = a["repo"], a["file"], a["line"], a["column"]
        if (key in anchors or loc in locations or a["level"] != "L0" or
                key != f"{a['repo'][0].upper()}{a['repo_rank']:02d}"):
            raise ValueError(f"invalid or duplicate entry {key} {loc}")
        lines = (ROOTS[a["repo"]] / a["file"]).read_text(encoding="utf-8-sig").splitlines()
        body = "\n".join(lines[a["line"] - 1:a["end"]])
        if (hashlib.sha256(body.encode()).hexdigest() != a["sha256"] or
                not all(p in body for p in a["patterns"])):
            raise ValueError(f"{key} source drift at {loc}")
        anchors[key], source[key] = a, body
        locations.add(loc)
    if set(anchors) != {f"{p}{i:02d}" for p in "ST" for i in range(1, 26)}:
        raise ValueError("expected ranks 1 through 25 in each repository")


def solve(label, expected, *constraints):
    solver = Solver()
    solver.set(timeout=5000)
    solver.add(*constraints)
    result = solver.check()
    if result != expected:
        detail = solver.reason_unknown() if result == unknown else (
            solver.model() if result == sat else "no witness")
        raise RuntimeError(f"{label} expected {expected}, got {result} ({detail})")
    if result == sat:
        m = solver.model()
        return ", ".join(f"{d.name()}={m[d]}" for d in sorted(m, key=str))


def prove(key, domain, actual, contract, fault, mutant):
    """Check both implementations against exactly the same postcondition."""
    row = anchors[key]
    label = row["model"]
    if key in proved:
        raise ValueError(f"duplicate proof {key}")
    solve(label + " domain", sat, domain)
    solve(label, unsat, domain, Not(contract(actual)))
    witness = solve(label + " " + fault, sat, domain, Not(contract(mutant)))
    print(f"UNSAT {label} {row['qualified']} ({row['file']}:{row['line']})")
    print(f"SAT mutant {label} {fault} [{witness}]")
    proved.add(key)


def finding(key, description, *facts):
    witness = solve(key + " discrepancy", sat, *facts)
    findings.append(key)
    print(f"[FIND] {key} {description} [{witness}]")


def between(x, lo, hi):
    return And(lo <= x, x <= hi)


def one_of(x, *values):
    return Or(*[x == v for v in values])


def dispatch(x, cases, fallback=-1):
    result = fallback
    for k, v in reversed(list(cases)):
        result = If(x == k, v, result)
    return result


def enum_map(key, pattern, names, outputs, fault, replacement, default=-1):
    """Extract actual cases. Input and result IDs use independent reference lists."""
    rows = re.findall(pattern, source[key])
    if len(rows) != len(names):
        raise ValueError(f"{key} unexpected case count {len(rows)}")
    ids = list(dict.fromkeys(outputs))
    x = Int("tag")
    cases = [(names.index(k), ids.index(v)) for k, v in rows]
    bad = [(k, ids.index(replacement) if k == 0 else v) for k, v in cases]
    # One condition per constructor plus one for the entire residual domain.
    def contract(y):
        return And(Implies(Not(between(x, 0, len(names)-1)), y == default),
                   *[Implies(x == i, y == ids.index(o)) for i, o in enumerate(outputs)])
    prove(key, True, dispatch(x, cases, default), contract, fault, dispatch(x, bad, default))


def stdx_chir():
    # S01: model each value pass by the set of tags it visits, 1-based ID.
    tags = "FUNCTION GLOBALVAR BLOCK BLOCKGROUP LOCALVAR".split()
    blocks = source["S01"].split("match (valueElemKind) {")[1:]
    passes = [[tags.index(v) for v in re.findall(r"ValueElem_(\w+)", b.split("}")[0])]
              for b in blocks]
    kind, index, count = Ints("kind id count")
    def visits(delta):
        return (index - delta, *[one_of(kind, *p) for p in passes])
    def schedule(out):
        slot, eager, main, locals_ = out
        return And(between(slot, 0, count-1), slot+1 == index,
                   eager == (kind < 2), main == (kind < 4), locals_ == (kind == 4),
                   Not(And(main, locals_)))
    prove("S01", And(between(index, 1, count), count < 2**32, between(kind, 0, 5)),
          visits(1), schedule, "zero-based ID treated as slot", visits(0))

    # S05: extract indexed accesses per constructor. Tuple and VArrayExpr
    # consume whole lists. RawArrayLiteralInit separately indexes elements[0].
    groups = ["Exit Exclave StartRegion EndRegion GetException",
              "Box CastToConcrete CastToGeneric Constant GetRtti Goto Load StaticCast UnboxToRef UnboxToValue",
              "Store", "RawArrayInitByValue VArrayBuilder"]
    arities = {name: i for i, group in enumerate(groups) for name in group.split()}
    tags = list(arities) + ["RaiseException", "RawArrayLiteralInit", "Tuple", "VArrayExpr"]
    kind, n = Ints("expr_kind operand_count")
    arms = re.findall(r"case ExprKind\.(\w+) =>(.*?)(?=case )", source["S05"], re.S)
    def max_index(threshold):
        cases = []
        for name, body in arms:
            reads = [int(x) for x in re.findall(r"(?:operands|elements)\[(\d+)\]", body)]
            highest = max(reads, default=-1)
            if name == "RaiseException":
                highest = If(n > threshold, highest, min(reads))
            cases.append((tags.index(name), highest))
        return dispatch(kind, cases, -2)
    valid = Or(*[And(kind == tags.index(t), n == count) for t, count in arities.items()],
               And(kind == tags.index("RaiseException"), between(n, 1, 2)),
               And(kind == tags.index("RawArrayLiteralInit"), n >= 1),
               And(one_of(kind, tags.index("Tuple"), tags.index("VArrayExpr")), n >= 0))
    prove("S05", valid, max_index(1), lambda i: between(i, -1, n-1),
          "read second operand at arity one", max_index(0))

    # S06: summarize each of the four offset loops by existence of a zero.
    pairs = ["type", "value", "expr", "def"]
    sizes = [Ints(f"{p}_kinds {p}_tables") for p in pairs]
    holes = [Bool(p + "_zero_offset") for p in pairs]
    zero_kind = Bool("zero_value_kind")
    failures = [a != b for a, b in sizes] + holes
    domain = And(*[And(a >= 0, b >= 0, Implies(z, b > 0))
                   for (a, b), z in zip(sizes, holes)], Implies(zero_kind, sizes[1][0] > 0))
    valid = And(*[And(a == b, Not(z)) for (a, b), z in zip(sizes, holes)], Not(zero_kind))
    prove("S06", domain, Not(Or(*failures, zero_kind)), lambda ok: ok == valid,
          "allow zero value kind", Not(Or(*failures)))

    # S10: error=-2, cache hit=-1, otherwise the physical wire slot.
    i, length = Ints("id type_count")
    hit = Bool("cached")
    lookup = If(i == 0, -2, If(hit, -1, i-1))
    prove("S10", And(between(i, 0, length), length < 2**32), lookup,
          lambda slot: And((slot == -2) == (i == 0), (slot == -1) == And(i > 0, hit),
                           Implies(slot >= 0, And(slot+1 == i, slot < length))),
          "use one-based slot", If(i == 0, -2, If(hit, -1, i)))

    basic = ("Bool Int8 Int16 Int32 Int64 IntNative UInt8 UInt16 UInt32 UInt64 "
             "UIntNative Float16 Float32 Float64 CString Unit Nothing Rune This").split()
    wire = [x.replace("Native", "_Native").replace("CString", "C_String")
            .replace("Bool", "Boolean").upper() for x in basic]
    def builder(name):
        if name.startswith(("Int", "UInt")):
            return "IntType.get" + name
        if name.startswith("Float"):
            return "FloatType.get" + name
        return name + "Type.get"
    constructors = [builder(name) for name in basic]
    enum_map("S12", r"CHIRTypeKind_(\w+) => ([\w.]+)\(modal: modal\)", wire,
             constructors, "Boolean decoded as Int8", "IntType.getInt8")

    # Builtins differ from the basic builder set by This and three containers.
    universe = basic + ["RawArray", "VArray", "CPointer", "Tuple", "Func", "Generic"]
    members = [universe.index(k) for k in re.findall(r"== TypeKind.\x60?(\w+)", source["S16"])]
    k = Int("kind")
    expected = And(between(k, 0, universe.index("CPointer")), k != universe.index("This"))
    prove("S16", True, one_of(k, *members), lambda v: v == expected,
          "classify This as builtin", one_of(k, *members, universe.index("This")))


def stdx_numbers():
    # S02: next digit after the fast loop, on the last numeric character.
    v, d = Ints("prefix digit")
    neg = Bool("negative")
    limit = 2**63
    mag = 10*v + d
    signed = If(neg, -mag, mag)
    def append(threshold):
        ok = And(v <= threshold, Or(mag < limit, And(neg, mag == limit)))
        return ok, If(And(neg, mag == limit), -limit, If(neg, -mag, mag))
    prove("S02", And(between(v, 10**17, limit), between(d, 0, 9)), append(limit//10),
          lambda r: And(r[0] == between(signed, -limit, limit-1),
                        Implies(r[0], And(r[1] == signed, mag < 2**64))),
          "reject quotient boundary", append(limit//10-1))

    # S03: byte-copy geometry only. No cryptographic operations are modeled.
    n, width = Ints("input_bytes buffer_bytes")
    size = If(n > width, width, n)
    start = If(n > width, n-width, 0)
    def fit(out):
        src, dst, length = out
        return And(src >= 0, dst >= 0, length >= 0, src + length == n,
                   dst + length == width, Or(src == 0, dst == 0))
    prove("S03", And(n >= 0, n < 2**64, between(width, 1, 2**31-1)),
          (start, width-size, size), fit, "copy prefix on truncation", (0, width-size, size))

    # S11: snprintf gives required characters excluding NUL, negative on error.
    cap, off, ret = Ints("capacity offset ret")
    remaining = cap-off
    def cursor(test):
        return If(Or(ret < 0, test), -1, off+ret)
    prove("S11", And(off >= 0, off+1 < cap), cursor(ret >= remaining),
          lambda nxt: And((nxt == -1) == Or(ret < 0, off+ret >= cap),
                          Implies(nxt != -1, And(nxt < cap, nxt-off == ret))),
          "advance on exact truncation", cursor(ret > remaining))


def stdx_syntax():
    ops = ("Add And BitAnd BitOr BitXor Coalescing Composition Div Equal Exp Ge Gt Le "
           "LShift Lt Mod Mul NotEq Or Pipeline RShift Sub").split()
    enum_map("S04", r"SyntaxNodeKind\.(\w+)Token => BinaryOpKind\.(\w+)",
             ops, ops, "translate Add as Sub", "Sub")
    rows = re.findall(r"BinaryOpKind\.(\w+) => SyntaxNodeKind\.(\w+)Token.size", source["S07"])
    pos, k = Ints("start op")
    sizes = [Int(name + "_size") for name in ops]
    choices = [(ops.index(name), sizes[ops.index(token)]) for name, token in rows]
    end = pos + dispatch(k, choices, 0)
    def span(stop):
        return And(Implies(Not(between(k, 0, len(ops)-1)), stop == pos),
                   *[Implies(k == i, stop-pos == width) for i, width in enumerate(sizes)])
    prove("S07", And(pos >= 0, *[s > 0 for s in sizes]), end, span,
          "inclusive end for Add", If(k == 0, end-1, end))

    # S09: a candidate identifier followed eventually by a committing arrow.
    # prev = other / dot / open paren / comma / bit-or, next = other / dot / open.
    depth, prev, nxt = Ints("depth prev next")
    commit = Bool("top_level_arrow_before_abort")
    nested = And(one_of(prev, 2, 3, 4), nxt != 2)
    flat = And(prev != 1, nxt != 2, nxt != 1)
    eligible = And(commit, Or(And(depth == 0, prev != 1, nxt == 0),
                              And(depth > 0, prev >= 2, nxt <= 1)))
    prove("S09", And(depth >= 0, between(prev, 0, 4), between(nxt, 0, 2)),
          And(commit, If(depth > 0, nested, flat)), lambda v: v == eligible,
          "publish before arrow", If(depth > 0, nested, flat))

    atoms = ("Bool Float16 Float32 Float64 Int8 Int16 Int32 Int64 IntNative "
             "UInt8 UInt16 UInt32 UInt64 UIntNative Rune Unit Nothing This").split()
    tokens = [{"Bool": "Boolean", "This": "ThisType"}.get(t, t) for t in atoms]
    enum_map("S23", r"AtomicTypeKind\.(\w+)Type => SyntaxNodeKind\.(\w+)Token",
             atoms, tokens, "build Float16 token for Bool", "Float16")
    enum_map("S24", r"SyntaxNodeKind\.(\w+)Token => AtomicTypeKind\.(\w+)Type",
             tokens, atoms, "decode Boolean as Unit", "Unit")


def stdx_dpor():
    # S08: two enabled actors after the decision-kind early return, before pruning.
    a, b, blocked, sender, d, at = Ints("a b blocked from_actor decision excluded_at")
    grant, xa, xb = Bools("self_grantable exclude_a exclude_b")
    def pick(inherit):
        result = -1
        for actor, excluded in [(b, xb), (a, xa)]:
            tried = Or(actor == blocked, And(actor == sender, Not(grant)), And(inherit, excluded))
            result = If(And(actor >= 0, Not(tried)), actor, result)
        return result
    def allowed(actor, excluded):
        return And(actor >= 0, actor != blocked, Or(actor != sender, grant),
                   Or(d != at, Not(excluded)))
    aa, ab = allowed(a, xa), allowed(b, xb)
    prove("S08", And(a != b, d >= 0, blocked >= 0, sender >= 0), pick(at == d),
          lambda x: And(Implies(aa, x == a), Implies(And(Not(aa), ab), x == b),
                        Implies(Not(Or(aa, ab)), x == -1)),
          "inherit exclusions across decisions", pick(True))

    # S15: one arbitrary index represents all writes to the two guide arrays.
    p, m, j, length = Ints("prefix sigma_size j old_size")
    mark, head = Bools("old_mark old_head")
    lc = p+m
    copy = And(j < p, j < length)
    marks = Or(And(copy, mark), j >= p)
    def post(out):
        marked, is_head = out
        return And(Implies(j < p, And(marked == And(j < length, mark),
                                      is_head == And(j < length, head))),
                   Implies(j >= p, And(marked, is_head == (j+1 == lc))))
    prove("S15", And(p >= 0, length >= 0, m >= 1, between(j, 0, lc-1)),
          (marks, Or(And(copy, head), j == lc-1)), post,
          "mark first suffix entry as head", (marks, Or(And(copy, head), j == p)))


def stdx_tar():
    names = ("V7RegularFile RegularFile ContiguousFile HardLink Symlink CharDevice "
             "BlockDevice Directory Fifo ExtendedHeader GlobalExtendedHeader GnuLongName "
             "GnuLongLink GnuSparse GnuDumpDir GnuMultiVolume GnuName GnuVolumeHeader").split()
    u = len(names)
    a, b, x, y = Ints("left_tag right_tag left_byte right_byte")
    dom = And(between(a, 0, u), between(x, 0, 255))
    pairs = re.findall(r"case \((\w+), (\w+)\) => true", source["S13"])
    known = Or(*[And(a == names.index(l), b == names.index(r)) for l, r in pairs])
    both = And(a == u, b == u)
    # Injective ordinal encoding with 256 extra codes for the unknown variant.
    encode = lambda t, v: If(t < u, t, u+v)
    prove("S13", And(dom, between(b, 0, u), between(y, 0, 255)),
          Or(known, And(both, x == y)), lambda v: v == (encode(a, x) == encode(b, y)),
          "ignore Unknown payload", Or(known, both))

    # Intern the known strings, reserve u..u+255 for decimal Unknown(byte).
    labels = re.findall(r'case (\w+) => "TarEntryType\.(\w+)"', source["S18"])
    display = [(names.index(l), names.index(r)) for l, r in labels]
    prove("S18", dom, dispatch(a, display, u+x), lambda v: v == encode(a, x),
          "omit Unknown byte", dispatch(a, display, u))

    literals = re.findall(r"case (\w+)\s+=> b'([^']+)'", source["S19"])
    table = [(names.index(k), 0 if c == r"\0" else ord(c)) for k, c in literals]
    flags = list(b"\x0007123456xgLKSDMNV")
    def round_trip(byte):
        # The inverse maps all other bytes to Unknown. Unknown is raw even
        # when its byte would collide with a standard flag.
        tag = dispatch(byte, enumerate_inverse, u)
        return If(a == u, byte == x, tag == a)
    enumerate_inverse = [(v, i) for i, v in enumerate(flags)]
    prove("S19", dom, dispatch(a, table, x), round_trip,
          "collapse unknown to NUL", dispatch(a, table, 0))

    # S17: two successive queued segments. Count only link expansions.
    hops = Int("hops")
    first, second = Bools("link_1 link_2")
    cap = int(re.search(r"MAX_SYMLINK_HOPS = (\d+)", source["S17"])[1])
    def process(maximum):
        after = If(first, If(hops+1 > maximum, -1, hops+1), hops)
        return If(Or(after == -1, Not(second)), after, If(after+1 > maximum, -1, after+1))
    total = hops + If(first, 1, 0) + If(second, 1, 0)
    prove("S17", between(hops, 0, 39), process(cap),
          lambda result: result == If(total <= 40, total, -1),
          "reject fortieth expansion", process(cap-1))


def stdx_http():
    # S14: final presence checks after individually valid fields.
    # method 0 missing, 1 CONNECT, 2 other. Upgrade already validated.
    method = Int("method")
    up, scheme, path = Bools("upgrade scheme path")
    def accepts(plain):
        return If(method == 0, False, If(plain, True, And(scheme, path)))
    valid = accepts(And(method == 1, Not(up)))
    prove("S14", between(method, 0, 2), valid,
          lambda v: v == And(method > 0, Implies(Or(method != 1, up), And(scheme, path))),
          "exempt extended CONNECT", accepts(method == 1))
    # The authority sentinel is the empty string, even after a prior empty field.
    first, second, final = Ints("first_authority_len second_authority_len stored_length")
    authority = 0
    accepted_twice = valid
    for length in (first, second):
        accepted_twice = And(accepted_twice, authority == 0)
        authority = If(accepted_twice, length, authority)
    finding("S14", "duplicate authority", method == 2, Not(up), scheme, path,
            first >= 0, second == 1, accepted_twice, final == authority, final != first)

    # S21: two syntactically parsed parameters, 0 unrelated, 1 valid boundary,
    # 2 invalid boundary. Return the selected parameter index or -1.
    a, b = Ints("param0 param1")
    def select(check_duplicate):
        old = If(a == 1, 0, -1)
        return If(Or(a == 2, b == 2, And(check_duplicate, old >= 0, b == 1)),
                  -1, If(b == 1, 1, old))
    prove("S21", And(between(a, 0, 2), between(b, 0, 2)), select(True),
          lambda i: And((i == 0) == And(a == 1, b == 0),
                        (i == 1) == And(a == 0, b == 1), between(i, -1, 1)),
          "last boundary wins", select(False))

    # S22: canonical absolute prefix with d components, then dot(s).
    # If slash is absent, the fast path returns the original literal tail.
    d, dots = Ints("depth dot_count")
    slash = Bool("trailing_slash")
    pop = If(d > 0, d-1, 0)
    def segments(skip_parent):
        # i is at the first dot. Lengths below are measured from i.
        remaining = dots + If(slash, 1, 0)
        slow = And(1 < remaining, Or(And(dots == 1, slash),
                                     And(dots == 2, 2 < remaining, slash)))
        processed = If(Or(dots == 1, skip_parent), d, pop)
        return If(slow, processed, d+1)
    norm = If(And(dots == 2, d > 0), d-1, d)
    dom = And(d >= 0, between(dots, 1, 2))
    prove("S22", And(dom, slash), segments(False), lambda depth: depth == norm,
          "discard parent without popping", segments(True))
    finding("S22", "terminal /a/.. retained", dom, d == 1, dots == 2,
            Not(slash), segments(False) != norm)


def stdx_formats():
    # S20: one optional field following a valid prefix, versions zero-based.
    v, last, tag = Ints("version last_tag tag")
    ctx, prim = Bools("context_specific primitive")
    def allowed(min_version):
        return And(ctx, dispatch(tag, [
            (1, Not(Or(v < 1, last >= 1))), (2, Not(Or(v < 1, last >= 2))),
            (3, Not(Or(v < min_version, last >= 3, prim)))], False))
    spec = And(ctx, between(tag, last+1, 3), v >= 1, Implies(tag == 3, And(v == 2, Not(prim))))
    prove("S20", And(between(v, 0, 2), between(last, 0, 3), tag >= 0),
          allowed(2), lambda ok: ok == spec, "permit extensions in v2", allowed(1))

    # S25: arbitrary destination byte after expanding ::. A shifted suffix
    # is copied backwards so each source byte is read before overwrite.
    used, at, j = Ints("used gap_start dst")
    gap = 16-used
    def origin(n):
        # Track one arbitrary destination through both loops. -2 is
        # uninitialized and -1 denotes a zero written by the second loop.
        cell = If(j < used, j, -2)
        for i in reversed(range(16)):
            # Earlier copies target higher offsets, so i still holds byte i.
            cell = If(And(at <= i, i < used, j == i+n), i, cell)
        for i in reversed(range(16)):
            cell = If(And(at <= i, i < at+n, j == i), -1, cell)
        return cell
    def expand(i):
        return And(Implies(j < at, i == j), (i == -1) == between(j, at, at+gap-1),
                   Implies(j >= at+gap, And(between(i, at, used-1), i < j, used-i == 16-j)))
    prove("S25", And(between(used, 0, 14), used%2 == 0, between(at, 0, used),
                     at%2 == 0, between(j, 0, 15)), origin(gap), expand,
          "shorten zero run", origin(gap-1))


def tools_data():
    # T01: equivalence to interval subtraction for the source's literal policy,
    # including its exceptions, after four octets have been parsed.
    a, b, c, d = Ints("a b c d")
    def classify(last):
        private = Or(a == 10, And(a == 172, between(b, 16, last)), And(a == 192, b == 168))
        return If(private, False,
                  If(between(a, 224, 239), And(a == 224, b+c+d == 0),
                     If(Or(a == 127, a+b+c+d == 0), False,
                        If(And(a == 169, b == 254, c <= 254), c+d == 0,
                           Not(And(a == 255, b == 255, c == 255, d == 255))))))
    packed = ((a*256+b)*256+c)*256+d
    excepted = [(0, 0), (0x0a000000, 0x0affffff), (0x7f000000, 0x7fffffff),
                (0xac100000, 0xac1fffff), (0xc0a80000, 0xc0a8ffff),
                (0xe0000001, 0xefffffff), (0xa9fe0001, 0xa9fefeff),
                (0xffffffff, 0xffffffff)]
    prove("T01", And(*[between(i, 0, 255) for i in (a, b, c, d)]), classify(31),
          lambda v: v == Not(Or(*[between(packed, l, h) for l, h in excepted])),
          "omit 172.31", classify(30))

    # T02: lastAddress is the prefix maximum of inclusive saturated ends.
    addr, size, prev = Ints("address size prior_max")
    top = 2**64-1
    def maximum(delta):
        end = If(delta > top-addr, top, addr+delta)
        return If(end > prev, end, prev)
    def extent(last):
        upper = If(addr+size > top, top, addr+size-1)
        return And(last >= prev, last >= upper, Or(last == upper, last == prev))
    prove("T02", And(between(addr, 1, top), between(size, 1, top), between(prev, 0, top)),
          maximum(size-1), extent, "use exclusive end", maximum(size))

    # T03: three union members, -2 null, -1 undefined, >=0 concrete type ID.
    members = Ints("member0 member1 member2")
    def lower(skip_undefined):
        count, sole = 0, -1
        for ty in members:
            keep = Not(Or(ty == -2, And(skip_undefined, ty == -1)))
            count = If(keep, count+1, count)
            sole = If(keep, ty, sole)
        # option payload ID, or -3 for JSValue
        return If(count == 1, sole, -3)
    concrete = Sum([If(t >= 0, 1, 0) for t in members])
    prove("T03", And(*[t >= -2 for t in members]), lower(True),
          lambda result: And((result == -3) == (concrete != 1),
                             *[Implies(And(concrete == 1, t >= 0), result == t) for t in members]),
          "count undefined as concrete", lower(False))

    # T04: sorted targets [default, A, B], counts of eligible single-target files.
    counts = Ints("default_files a_files b_files")
    def choose(replace_tie):
        best, winner = -1, -1
        for i, n in enumerate(counts):
            take = Or(n > best, And(n == best, Or(i == 0, replace_tie)))
            best, winner = If(take, n, best), If(take, i, winner)
        return winner
    def best_target(w):
        return And(between(w, 0, 2), *[
            Implies(w == i, And(*[count > other if j < i else count >= other
                                   for j, other in enumerate(counts)]))
            for i, count in enumerate(counts)])
    prove("T04", And(*[n > 0 for n in counts]), choose(False), best_target,
          "last target wins tie", choose(True))

    # T06: pull the actual sequence-valued assignments from the deserializer.
    fields = "includeRules excludeRules authors tag category license".split()
    keys = "BUNDLE_INCLUDE BUNDLE_EXCLUDE META_AUTHORS META_TAG META_CATEGORY META_LICENSE".split()
    rows = re.findall(r"result\.(\w+) = Array<String>.deserialize\(\(dms.get\((\w+)\) as "
                      r"DataModelSeq\) \?\? DataModelSeq\(\)\)", source["T06"])
    field = Int("field")
    seq = [Bool(k + "_is_seq") for k in keys]
    sizes = [Int(k + "_length") for k in keys]
    def read(swap):
        cases = []
        for name, key in rows:
            i = keys.index("BUNDLE_INCLUDE" if swap and name == "excludeRules" else key)
            cases.append((fields.index(name), If(seq[i], sizes[i], 0)))
        return dispatch(field, cases)
    def length(out):
        return And(*[Implies(field == i, If(seq[i], out == sizes[i], out == 0))
                     for i in range(len(keys))])
    prove("T06", And(between(field, 0, 5), *[n >= 0 for n in sizes]), read(False), length,
          "read exclude rules from include", read(True))

    # T07: four decimal digits. Symbolically execute the first-nonzero loop.
    digits = Ints("thousands hundreds tens units")
    number = Sum([d * 10**(3-i) for i, d in enumerate(digits)])
    first = -1
    for i, digit in enumerate(digits):
        first = If(And(first == -1, digit >= 1, digit <= 9), i, first)
    def stripped(zero_width):
        return If(first == -1, zero_width, 4-first)
    def shortest(n):
        return And(between(n, 1, 4), *[
            Implies(n == w, between(number, 0 if w == 1 else 10**(w-1), 10**w-1))
            for w in range(1, 5)])
    prove("T07", And(*[between(d, 0, 9) for d in digits]), stripped(1), shortest,
          "empty all-zero integer", stripped(0))


def tools_flags():
    # T05: native, noncomponent Wasm, wasip2, wasip3. Assume valid input paths.
    target = Int("target")
    async_, world, wit, pgo = Bools("wasm_async world wit pgo_generate")
    wasm, component, p3 = target > 0, target >= 2, target == 3
    def accept(require_wit):
        return Not(Or(And(async_, Not(wasm)), And(async_, Not(p3)),
                      And(Or(world, wit), Not(component)), And(require_wit, world, Not(wit)),
                      And(pgo, wasm)))
    spec = And(Implies(async_, target == 3), Implies(world, wit),
               Implies(wit, one_of(target, 2, 3)), Implies(pgo, target == 0))
    prove("T05", between(target, 0, 3), accept(True), lambda v: v == spec,
          "allow world without wit", accept(False))

    # T10: advance past --pgo-gen on Wasm. A separated value is optional.
    left = Int("tokens_left")
    bare, dash = Bools("bare_flag next_is_option")
    def skip(check_dash):
        return If(And(bare, left > 1, Or(Not(check_dash), Not(dash))), 2, 1)
    prove("T10", left >= 1, skip(True),
          lambda n: And(between(n, 1, left), (n == 1) == Or(Not(bare), left == 1, dash),
                        n <= 2), "consume following switch", skip(False))

    # T12: C binding futures in input order, exceptions count as status 1.
    codes = Ints("exit0 exit1 exit2")
    raised = Bools("throws0 throws1 throws2")
    def aggregate(replace):
        status = 0
        for throws, rc in zip(raised, codes):
            status = If(Or(status == 0, replace), If(throws, 1, rc), status)
        return status
    expected = 0
    for throws, code in reversed(list(zip(raised, codes))):
        expected = If(throws, 1, If(code != 0, code, expected))
    prove("T12", And(*[between(c, 0, 255) for c in codes]), aggregate(False),
          lambda status: status == expected, "last future overwrites failure", aggregate(True))

    # T13: input dispatch through the missing-JSON early return.
    exists, ts, ets, json_exists = Bools("exists d_ts d_ets generated")
    def action(invalid):
        return If(invalid, -1, If(Not(json_exists), 0, 1))
    valid = And(exists, Or(ts, ets))
    prove("T13", Not(And(ts, ets)), action(Or(Not(exists), And(Not(ts), Not(ets)))),
          lambda v: And((v == -1) == Not(valid), (v == 0) == And(valid, Not(json_exists)),
                        (v == 1) == And(valid, json_exists)),
          "drop d.ets suffix", action(Or(Not(exists), Not(ts))))

    # T14: error / help / version / start, after scanning CLI options.
    err, help_, version, sdk = Bools("cli_error help version sdk_nonempty")
    def mode(needs_sdk):
        return If(err, -1, If(help_, 0, If(version, 1, If(needs_sdk, -1, 2))))
    run = And(Not(err), Not(help_), Not(version), sdk)
    prove("T14", True, mode(Not(sdk)),
          lambda m: And((m == 2) == run, (m == 0) == And(Not(err), help_),
                        (m == 1) == And(Not(err), Not(help_), version), between(m, -1, 2)),
          "start without SDK", mode(False))

    # T22: escape inside double quotes, consuming a single following rune.
    rune = Int("rune")
    def append(lose_slash):
        simple = Or(rune == 34, rune == 92, lose_slash)
        return If(simple, 1, 2), If(simple, rune, 92), rune
    def preserved(out):
        size, first, last = out
        return And(last == rune, If(one_of(rune, 34, 92),
                                    And(size == 1, first == rune), And(size == 2, first == 92)))
    prove("T22", between(rune, 0, 127), append(False), preserved,
          "drop backslash for unknown escape", append(True))

    # T23: count reporting arguments and record whether the path is defaulted.
    fmt, path, bench = Bools("format explicit_path bench")
    def report(enabled):
        return If(enabled, If(fmt, 2, 1), 0), And(enabled, Not(path))
    def report_spec(out):
        argc, default = out
        return And((argc == 2) == fmt, (argc > 0) == Or(path, bench, fmt),
                   default == And(Not(path), Or(bench, fmt)))
    prove("T23", True, report(Or(fmt, path, bench)), report_spec,
          "omit benchmark default path", report(Or(fmt, path)))

    # T25: long-option resolution, with 0/1/2 arity = none/required/optional.
    matches, arity = Ints("prefix_matches arity")
    exact, inline, more = Bools("exact inline next_available")
    def consume(unique):
        found = Or(exact, unique)
        return If(Not(found), -1, If(inline, If(arity == 0, -1, 1),
                                     If(arity == 1, If(more, 2, -1), 1)))
    ok = And(Or(exact, matches == 1), Implies(inline, arity != 0),
             Implies(arity == 1, Or(inline, more)))
    prove("T25", And(matches >= 0, between(arity, 0, 2)), consume(matches == 1),
          lambda n: And((n != -1) == ok, Implies(ok, n == If(And(arity == 1, Not(inline)), 2, 1))),
          "accept ambiguous prefix", consume(matches > 0))


def tools_lint():
    # T08: a store inside walkFlow, before the inline assembly and call checks.
    element, env, known, bindings, local = Bools("element environment root_known bindings local")
    def write(skip_local):
        return If(And(element, env), False, And(known, Or(Not(skip_local), Not(local))))
    prove("T08", True, write(bindings),
          lambda w: w == And(known, Implies(element, Not(env)), Implies(bindings, Not(local))),
          "record bound local", write(False))

    # T09: two single-edge sequences, first inversion pass.
    a, b, x, y, i, j = Ints("u v x y line1 line2")
    same = Bool("same_function")
    def emit(match):
        return If(Or(same, Not(match)), 0, If(i > j, 1, 2))
    def inversion(later):
        return And((later != 0) == And(Not(same), a == y, b == x),
                   Implies(later != 0, later == If(j >= i, 2, 1)))
    prove("T09", And(a != b, x != y, i > 0, j > 0), emit(And(x == b, y == a)),
          inversion, "match parallel edges", emit(And(x == a, y == b)))

    # T15: RefExpr, tainted identifier or external function (no initializer recursion).
    active, match, external = Bools("already_active taint_match external_function")
    start, log = Ints("variable_position log_position")
    def records(before):
        return If(active, 0, If(And(match, before), 1, 0) + If(external, 1, 0))
    clean = Or(active, And(Not(external), Or(Not(match), start >= log)))
    prove("T15", And(start >= 0, log >= 0, start != log), records(start < log),
          lambda n: (n == 0) == clean,
          "record later taint", records(True))

    # T16: direct assignments, or assignments desugared into calls.
    call, resolved, effect = Bools("desugared_call resolved effect")
    def assignment(require_effect):
        return If(call, And(resolved, Or(Not(require_effect), effect)), True)
    prove("T16", And(Implies(effect, resolved), Implies(resolved, call)), assignment(True),
          lambda v: Not(v) == And(call, Or(Not(resolved), Not(effect))),
          "emit on pure callee", assignment(False))

    # T18: one assignment event, with purification state from earlier events.
    same_name, scope, file, old, ext = Bools("name_match same_scope same_file purified external")
    line, sink = Ints("assignment_line log_line")
    def update(earlier):
        return If(Not(same_name), old, If(And(scope, file, earlier), Not(ext), old))
    change = And(same_name, file, scope, line < sink)
    prove("T18", And(line > 0, sink > 0), update(line < sink),
          lambda v: And(Implies(change, v != ext), Implies(Not(change), v == old)),
          "purify on same line", update(line <= sink))

    # T20: a constructor assignment followed by a bare-reference assignment
    # in deserialize. Both LHS names have already been resolved.
    field, direct, equal, read = Bools("declared_field ctor_deserialize same_name rhs_deserialize")
    def warnings(track):
        assigned = And(field, Or(track, Not(direct)))
        return And(field, direct), And(read, equal, assigned)
    def warning_spec(out):
        ctor, later = out
        return And(ctor == And(field, direct), Not(And(ctor, later)),
                   Or(ctor, later) == And(field, Or(direct, And(equal, read))))
    prove("T20", True, warnings(False), warning_spec,
          "also track directly flagged field", warnings(True))

    # T21: effect summary of a body after traversal, including both early exits.
    cached, active, call, external, op = Bools("cached active recursive_effect external operation")
    def summary(local_effect):
        return If(cached, True, If(active, False, Or(call, local_effect)))
    no_effect = And(Not(cached), Or(active, And(Not(call), Or(Not(external), Not(op)))))
    prove("T21", True, summary(And(external, op)), lambda r: Not(r) == no_effect,
          "treat any operation as effect", summary(op))


def tools_labels():
    labels = ("Error NIL EOF Text String String String String Bool Integer Float DateTime LocalTime "
              "Array ArrayEnd TableStart TableEnd ArrayTableStart ArrayTableEnd KeyStart KeyEnd "
              "CommentStart InlineTableStart InlineTableEnd").split()
    kinds = [s.upper() for s in labels]
    kinds[5:8] = ["RAWSTRING", "MULTILINESTRING", "RAWMULTILINESTRING"]
    enum_map("T11", r'case (\w+) => (?:return )?"(\w+)"', kinds, labels,
             "render Error as EOF", "EOF")
    keys = ("Import Let Spawn Synchronized Main MacroQuote Foreign While Extend Type Operator "
            "GlobalVariable Enum Class Struct Interface Generic When Match TryCatch HigherOrderFunc").split()
    names = ("import package|let variable|spawn|synchronized|main function|macro definition|"
             "cross-language|while loop|extend|type alias|operator overloading|global variable|"
             "enum definition|class definition|struct definition|interface definition|"
             "generic definition|conditional compilation|pattern matching|catch exceptions|"
             "higher order function").split("|")
    enum_map("T19", r'case "(\w+)" => "([^"]+)"', keys, names, "label Import as Let", "let variable")


def tools_types():
    # T17: fresh anonymous literal with two distinct direct type references.
    # The generated declaration and use must have the same parameter count.
    ga, gb = Bools("first_is_owner_param second_is_owner_param")
    def generate(in_scope, drop_second=False):
        params = If(And(in_scope, ga), 1, 0) + If(And(in_scope, gb), 1, 0)
        args = If(And(drop_second, in_scope, gb), params-1, params)
        return params, args
    def capture(out):
        decl, use = out
        return And(decl == use, (decl == 2) == And(ga, gb), (decl == 0) == Not(Or(ga, gb)))
    prove("T17", True, generate(True), capture, "drop second type argument", generate(True, True))
    # Read the TsArray call and check whether it forwards the owner scope.
    array_arm = source["T17"].split("case TsArray(elemTy) =>")[1].split("case TsOptional")[0]
    args = re.search(r"scanTypeForAnonymousInterface\(([^)]*)\)", array_arm)[1]
    forwarded = "genericParameters: genericParameters" in args
    nested_params = Int("nested_params")
    if not forwarded:
        raise ValueError("T17 array arm must forward the owner type parameters")
    solve("T17 array keeps owner type parameters", unsat,
          nested_params == generate(forwarded)[0], nested_params != generate(True)[0])
    solve("T17 array without forwarding", sat, ga, Not(gb),
          nested_params == generate(False)[0], nested_params != generate(True)[0])

    # T24: three characters at end of value. accept backs up only the
    # mismatched rune. A successful 'n' followed by failed 'f' leaves one rune.
    a, b, c = Ints("initial second third")
    def lex(allow_nan):
        def accept(pos, ch):
            matched = If(pos == 1, b, If(pos == 2, c, -1)) == ord(ch)
            return matched, If(matched, pos+1, pos)
        start = one_of(a, ord("i"), ord("n"))
        got_n, cursor = accept(1, "n")
        got_f, _ = accept(cursor, "f")
        nf = And(got_n, got_f)
        # On the second alternative the first test may have consumed 'n'.
        got_a, cursor = accept(cursor, "a")
        last_n, _ = accept(cursor, "n")
        an = And(got_a, last_n, allow_nan)
        return And(start, Or(nf, an))
    def word(s):
        return And(*[v == ord(ch) for v, ch in zip((a, b, c), s)])
    letters = And(*[between(v, ord("a"), ord("z")) for v in (a, b, c)])
    # Characterize the implemented language separately from the intended one.
    intended = Or(word("inf"), word("nan"))
    prove("T24", letters, lex(True),
          lambda v: v == Or(intended, word("ian"), word("nnf")),
          "remove nan suffix", lex(False))
    for token in ("ian", "nnf"):
        finding("T24", f"unexpected FLOAT {token}", word(token), lex(True), Not(intended))


def main():
    start = perf_counter()
    load_sources()
    stdx_chir()
    stdx_numbers()
    stdx_syntax()
    stdx_dpor()
    stdx_tar()
    stdx_http()
    stdx_formats()
    tools_data()
    tools_flags()
    tools_lint()
    tools_labels()
    tools_types()
    if proved != set(anchors):
        raise ValueError(f"unverified entries {set(anchors) - proved}")
    print(f"PASS Wave 32 | {len(proved)} UNSAT proofs | {len(proved)} SAT mutants rejected | "
          f"{len(findings)} finding witnesses | {perf_counter()-start:.3f}s")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError) as exc:
        sys.exit(f"FAIL {exc}")
