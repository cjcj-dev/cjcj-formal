#!/usr/bin/env python3
"""Bounded-exhaustive models of CJO serialization, macro expansion and
incremental compilation in the self-hosted Cangjie compiler (cjcj).

What this is: hand transcriptions of the guards and algorithms cited beside each
proof, enumerated over small finite domains and compared with an oracle written
separately from the transcription. What it is not: it does not execute cjcj and
does not prove anything outside the stated domains. anchors.json ties the cited
source text to the transcriptions, so source drift is noticed there.

[PASS] invariant held on every case, or a mutated guard was detected.
[FAIL] invariant violated, or a mutated guard went unnoticed (exit 1).
[FIND] source discrepancy reproduced in the model only; never affects the exit.

Pure standard library, no solver.
"""
import itertools
import struct
import sys
import time

FAILS, FINDS = [], []
T0 = time.time()


def check(name, bad, detail=""):
    print(f"[{'PASS' if bad is None else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    if bad is not None:
        print(f"       counterexample: {bad}")
        FAILS.append(name)


def control(name, bad):
    if bad is None:
        print(f"[FAIL] control not detected: {name}")
        FAILS.append("control: " + name)
    else:
        print(f"[PASS]   control detected: {name}  <- {str(bad)[:88]}")


def find(title, lines):
    print(f"[FIND] {title}")
    for line in lines:
        print(f"       {line}")
    FINDS.append(title)


def prove(name, model, mutants):
    """model(mutant) -> (cases, first counterexample or None)."""
    cases, bad = model(None)
    if cases == 0:
        bad = "vacuous: no cases enumerated"
    check(name, bad, f"{cases} cases")
    for mutant in mutants:
        control(f"{name.split(' ')[0]} {mutant}", model(mutant)[1])


class Diverge(Exception):
    pass


# ---------------------------------------------------------------- Proof 1: CJO
# modules/src/CjoTypeWriter.cj SaveType, modules/src/CjoTypeLoader.cj LoadType.
PRIM, TUPLE, FUNC, GENERIC = "prim", "tuple", "func", "generic"


class Ty:
    __slots__ = ("kind", "name", "args", "modes", "bounds")

    def __init__(self, kind, name="", args=(), modes=(), bounds=()):
        self.kind, self.name = kind, name
        self.args, self.modes, self.bounds = list(args), tuple(modes), list(bounds)


class TypeWriter:
    def __init__(self, mut):
        self.mut, self.memo, self.table = mut, {}, []

    def save(self, ty, depth=0):
        if depth > 30:
            raise Diverge("SaveType")
        if id(ty) in self.memo:
            return self.memo[id(ty)]
        index = len(self.table) + 1
        if self.mut != "memo_after_fill":
            self.memo[id(ty)] = index
        self.table.append(None)
        row = {"kind": ty.kind, "name": ty.name, "args": [self.save(a, depth + 1) for a in ty.args]}
        if any(ty.modes):
            row["modes"] = ([m for m in ty.modes if m] if self.mut == "write_only_nondefault_modes"
                            else list(ty.modes))
        bounds = sorted(ty.bounds, key=lambda b: b.name)
        row["bounds"] = [self.save(b, depth + 1) for b in bounds]
        self.memo[id(ty)] = index
        slot = index if self.mut == "fill_wrong_slot" else index - 1
        if slot < len(self.table):
            self.table[slot] = row
        return index


class TypeReader:
    """Non-generic types are interned, as TypeManager does (modelling assumption)."""

    def __init__(self, table, mut):
        self.table, self.mut = table, mut
        self.cache, self.intern = {}, {}

    def load(self, wire, depth=0):
        if depth > 60:
            raise Diverge("LoadType")
        if wire == 0 or wire > len(self.table):
            return None
        index = wire - (0 if self.mut == "wire_not_rebased" else 1)
        if index in self.cache:
            return self.cache[index]
        row = self.table[index] if index < len(self.table) else None
        if row is None:
            return None
        if row["kind"] == GENERIC:
            ty = Ty(GENERIC, row["name"])
            if self.mut != "cache_generic_after_bounds":
                self.cache[index] = ty
            if self.mut != "drop_upper_bounds":
                ty.bounds = [self.load(b, depth + 1) for b in row["bounds"]]
            self.cache[index] = ty
            return ty
        args = [self.load(a, depth + 1) for a in row["args"]]
        nparams = len(args) - 1 if row["kind"] == FUNC else 0
        modes = tuple(row.get("modes", [0] * nparams))
        key = (row["kind"], row["name"], tuple(map(id, args)), modes)
        ty = self.intern.setdefault(key, Ty(row["kind"], row["name"], args, modes))
        self.cache[index] = ty
        return ty


def isomorphic(a, b):
    """Oracle: builds one bijection between the two reachable graphs."""
    fwd, back, todo = {}, {}, [(a, b)]
    while todo:
        x, y = todo.pop()
        if x is None or y is None:
            return False
        if id(x) in fwd or id(y) in back:
            if fwd.get(id(x)) != id(y) or back.get(id(y)) != id(x):
                return False
            continue
        fwd[id(x)], back[id(y)] = id(y), id(x)
        if (x.kind, x.name, x.modes, len(x.args), len(x.bounds)) != \
                (y.kind, y.name, y.modes, len(y.args), len(y.bounds)):
            return False
        todo.extend(zip(x.args, y.args))
        todo.extend(zip(sorted(x.bounds, key=lambda t: t.name), sorted(y.bounds, key=lambda t: t.name)))
    return True


def type_graphs(n):
    """Every cycle passes through a generic; no two equal non-generic types."""
    for kinds in itertools.product((PRIM, TUPLE, FUNC, GENERIC), repeat=n):
        options = []
        for i, kind in enumerate(kinds):
            refs = [j for j in range(n) if j < i or kinds[j] == GENERIC]
            pairs = list(itertools.product(refs, repeat=2))
            if kind == PRIM:
                options.append([((), (), ())])
            elif kind == TUPLE:
                options.append([(p, (), ()) for p in pairs])
            elif kind == FUNC:
                options.append([((x, y, x), m, ()) for x, y in pairs for m in ((0, 0), (0, 1), (2, 0))])
            else:
                options.append([((), (), s) for r in range(n + 1)
                                for s in itertools.combinations(range(n), r)])
        for pick in itertools.product(*options):
            seen = [(kinds[i],) + pick[i] for i in range(n) if kinds[i] in (TUPLE, FUNC)]
            if len(set(seen)) != len(seen):
                continue
            nodes = [Ty(k, f"{k}{i}" if k in (PRIM, GENERIC) else "") for i, k in enumerate(kinds)]
            for node, (args, modes, bounds) in zip(nodes, pick):
                node.args, node.modes = [nodes[a] for a in args], modes
                node.bounds = [nodes[b] for b in bounds]
            # bound order on the wire is by String(); give structural types a stable one
            for i, node in enumerate(nodes):
                node.name = node.name or f"{node.kind}#{i}"
            yield pick, nodes


def model_type_roundtrip(mut):
    cases = 0
    for n in (1, 2, 3):
        for pick, nodes in type_graphs(n):
            for root in nodes:
                cases += 1
                try:
                    writer = TypeWriter(mut)
                    wire = writer.save(root)
                    if None in writer.table:
                        return cases, ("unfilled placeholder", pick)
                    if not isomorphic(root, TypeReader(writer.table, mut).load(wire)):
                        return cases, ("not isomorphic", pick)
                except Diverge as e:
                    return cases, (f"{e} diverges", pick)
    return cases, None


def model_wire_index(mut):
    """CheckCjoTypeIndex, SlotForWire, LoadFlatExprRaw: 1-based, 0 is absent."""
    cases = 0
    for size in range(7):
        rows = [f"row{i}" for i in range(size)]
        expected = {i + 1: rows[i] for i in range(size)}     # oracle: explicit table
        for wire in list(range(size + 4)) + [2**31 - 1, 2**31, 2**32 - 1]:
            cases += 1
            limit = size + 1 if mut == "accept_size_plus_one" else size
            absent = (wire == 0 and mut != "accept_zero") or (wire > limit and mut != "no_upper_bound")
            slot = None if absent else wire - 1
            if slot is not None and not 0 <= slot < size:
                return cases, f"wire {wire} of {size} reaches slot {slot}"
            if (None if slot is None else rows[slot]) != expected.get(wire):
                return cases, f"wire {wire} of {size} resolves to {slot}"
    return cases, None


def model_full_id(mut):
    """CreateFullIdForDecl vs GetDeclFromIndex; default-valued fields are elided."""
    current = 0 if mut == "current_sentinel_is_default" else -2
    invalid = -2 if mut == "invalid_equals_current" else -1
    decls = [("invalid",)] + [("local", i) for i in range(1, 4)] + \
            [("import", p, e) for p in range(3) for e in ("f", "g")]
    wires, cases = {}, 0
    for decl in decls:
        cases += 1
        pkg, export, index = {"invalid": lambda: (invalid, "", 0),
                              "local": lambda: (current, "", decl[1]),
                              "import": lambda: (decl[1], decl[2], 0)}[decl[0]]()
        wire = {k: v for k, v, d in (("p", pkg, 0), ("e", export, ""), ("i", index, 0)) if v != d}
        p, e, i = wire.get("p", 0), wire.get("e", ""), wire.get("i", 0)
        if p == -1:
            got = ("invalid",)
        elif p == -2:
            got = ("local", i) if i else None
        else:
            got = ("import", p, e)
        if got != decl:
            return cases, f"{decl} decodes to {got}"
        key = tuple(sorted(wire.items()))
        if key in wires:
            return cases, f"{decl} and {wires[key]} share a wire form"
        wires[key] = decl
    return cases, None


class OutOfBounds(Exception):
    pass


def flat_buffers():
    """Same table twice: vtable before the table, and vtable as the last bytes."""
    vt = struct.pack("<HHHH", 8, 12, 4, 8)                  # at 8
    table = struct.pack("<iII", 16 - 8, 7, 4)               # at 16; ref at 24 -> 28
    vec = struct.pack("<III", 2, 11, 22)                    # at 28
    yield struct.pack("<I", 16) + b"CJOF" + vt + table + vec
    table = struct.pack("<iII", 8 - 32, 7, 4)               # at 8; ref at 16 -> 20
    yield struct.pack("<I", 8) + b"CJOF" + table + vec + vt  # vec at 20, vtable at 32


def rd(buf, fmt, pos):
    size = struct.calcsize(fmt)
    if pos < 0 or pos + size > len(buf):
        raise OutOfBounds(pos)
    return struct.unpack_from(fmt, buf, pos)[0]


def verify_flat(buf, mut):
    """CjoVerifier.cj verifyTable/verifyField over FlatBufferRuntime.cj VerifyTableStart.
    Alignment, depth and table-count limits are left out: they only reject more."""
    n = len(buf)
    if n < 12 or buf[4:8] != b"CJOF":
        return False
    root = rd(buf, "<I", 0)
    if root < 8 or root + 4 > n:
        return False
    vt = root - rd(buf, "<i", root)
    if vt < 0 or vt + 2 > n:
        return False
    vsize = rd(buf, "<H", vt)
    if vsize & 1 and mut != "allow_odd_vtable":
        return False
    if vt + vsize > n and mut != "no_vtable_extent":
        return False
    if vsize < 4:
        return False
    size = rd(buf, "<H", vt + 2)
    if size < 4 or root + size > n:
        return False
    for slot, width in ((4, 4), (6, 4)):
        off = rd(buf, "<H", vt + slot) if slot < vsize else 0
        if slot == 6 and off == 0:
            return False                                      # RequiredRecord
        if off == 0:
            continue
        if off < 4 or (width > size - off and mut != "no_field_extent"):
            return False
        if slot == 6:
            ref = rd(buf, "<I", root + off) if root + off + 4 <= n else 0
            vec = root + off + ref
            if ref == 0 or vec + 4 > n:
                return False
            if mut != "no_vector_extent" and rd(buf, "<I", vec) * 4 > n - vec - 4:
                return False
    return True


def read_flat(buf):
    root = rd(buf, "<I", 0)
    vt = root - rd(buf, "<i", root)
    vsize = rd(buf, "<H", vt)
    offs = [rd(buf, "<H", vt + s) if s < vsize else 0 for s in (4, 6)]
    if offs[0]:
        rd(buf, "<I", root + offs[0])
    vec = root + offs[1] + rd(buf, "<I", root + offs[1])
    for i in range(min(rd(buf, "<I", vec), 64)):
        rd(buf, "<I", vec + 4 + 4 * i)


def model_flat_verify(mut):
    cases = 0

    def variants(base):
        for cut in range(len(base) + 1):
            yield f"truncate {cut}", base[:cut]
        for pos in range(len(base)):
            for value in range(256):
                yield f"byte {pos}={value}", base[:pos] + bytes([value]) + base[pos + 1:]
        for pos in range(8, len(base)):                      # corrupt and truncate
            for value in (0, 1, 4, 5, 6, 7, 8, 12, 16, 255):
                for cut in range(12, len(base)):
                    yield f"byte {pos}={value} cut {cut}", (base[:pos] + bytes([value]) + base[pos + 1:])[:cut]
    for base in flat_buffers():
        if not verify_flat(base, None):
            return 0, "well-formed buffer rejected"
        for label, buf in variants(base):
            cases += 1
            try:
                if verify_flat(buf, mut):
                    read_flat(buf)
            except OutOfBounds as e:
                return cases, f"{label}: read escapes at {e}"
    return cases, None


def proof1():
    print("== Proof 1: CJO wire format ==")
    prove("P1.1 SaveType/LoadType is an isomorphism, cyclic generic bounds included", model_type_roundtrip,
          ["memo_after_fill", "cache_generic_after_bounds", "fill_wrong_slot", "wire_not_rebased",
           "write_only_nondefault_modes", "drop_upper_bounds"])
    prove("P1.2 checked wire indices stay in the table and hit row wire-1", model_wire_index,
          ["accept_size_plus_one", "no_upper_bound", "accept_zero"])
    prove("P1.3 FullId sentinels are disjoint and decode to the same decl", model_full_id,
          ["current_sentinel_is_default", "invalid_equals_current"])
    prove("P1.4 a verified buffer is never read out of bounds", model_flat_verify,
          ["no_vtable_extent", "allow_odd_vtable", "no_field_extent", "no_vector_extent"])


# -------------------------------------------------------------- Proof 2: macro
# macro/src/TokenSerialization.cj, MacroCommon.cj GetTokenLenth.
IDENT, NL, STRING, RUNE, MULTI, RAW, DOLLAR, AT, LPAREN = range(9)
ESCAPES = {DOLLAR, AT, LPAREN}


def token_length(size, kind, delim):
    return {NL: 1, STRING: size + 2, RUNE: size + 3, MULTI: size + 6,
            RAW: size + (delim + 1) * 2}.get(kind, size)


def encode_tokens(tokens, mut=None):
    if not tokens:
        return b""
    out = [struct.pack("<I", len(tokens))]
    for kind, value, (file, line, col), end_col, single, delim in tokens:
        raw = value.encode()
        if kind in ESCAPES and col + 1 + len(raw) == end_col and mut != "no_escape_shift":
            col += 1
        out.append(struct.pack("<HI", kind, len(raw)) + raw)
        out.append(struct.pack("<Iii", file, line, col) if mut != "swap_line_column"
                   else struct.pack("<Iii", file, col, line))
        out.append(struct.pack("<H", single))
        if kind == RAW and mut != "drop_raw_delimiter":
            out.append(struct.pack("<H", delim))
    return b"".join(out)


def decode_tokens(buf, nul_as_text=True):
    if not buf:
        return []
    pos, out = 4, []

    def take(fmt):
        nonlocal pos
        values = struct.unpack_from(fmt, buf, pos)
        pos += struct.calcsize(fmt)
        return values
    for _ in range(struct.unpack_from("<I", buf)[0]):
        kind, size = take("<HI")
        value = buf[pos:pos + size].decode()
        pos += size
        if nul_as_text:
            value = value.replace("\0", "\\0")
        begin = take("<Iii")
        single = take("<H")[0]
        delim = take("<H")[0] if kind == RAW else 0
        out.append((kind, value, begin, begin[2] + token_length(len(value), kind, delim), single, delim))
    if pos != len(buf):
        raise ValueError(f"{len(buf) - pos} trailing bytes")
    return out


def lexed_tokens():
    """Single-line tokens with the End the lexer gives them; escapes span one more column."""
    for kind in range(9):
        for value in ("\n",) if kind == NL else ("x",) if kind in ESCAPES else ("a", "a|b"):
            for delim in (1, 2) if kind == RAW else (0,):
                for col in (1, 7):
                    for escaped in (0, 1) if kind in ESCAPES else (0,):
                        single = 1 if kind == STRING and col == 7 else 0
                        end = col + escaped + token_length(len(value), kind, delim)
                        yield (kind, value, (3, 9, col), end, single, delim), escaped


def model_token_codec(mut):
    pool, cases = list(lexed_tokens()), 0
    for n in (0, 1, 2):
        for picked in itertools.product(pool, repeat=n):
            cases += 1
            tokens = [t for t, _ in picked]
            # oracle: only an escaped token moves, and only its Begin
            want = [(k, v, (f, l, c + esc), end, s, d) for (k, v, (f, l, c), end, s, d), esc in picked]
            try:
                got = decode_tokens(encode_tokens(tokens, mut))
                again = decode_tokens(encode_tokens(got, mut))
            except (struct.error, ValueError, UnicodeDecodeError) as e:
                return cases, f"{tokens}: {e}"
            if got != want:
                return cases, f"{tokens} -> {got}"
            if again != got:
                return cases, f"second trip changed {got} -> {again}"
    return cases, None


# MacroEvaluation.cj CreateChildMacroCall / replaceTokenSpan.
def splice(tokens, spans, mut=None):
    """spans: ordered disjoint inclusive (start, end, replacement)."""
    parts, start = [], 0
    for lo, hi, repl in spans:
        parts.append(tokens[start:lo + 1 if mut == "keep_call_head" else lo])
        parts.append(repl)
        start = hi if mut == "resume_at_end_index" else hi + 1
    if mut != "drop_tail_part":
        parts.append(tokens[start:])
    return [t for part in parts for t in part]


def disjoint_spans(n, lo=0):
    yield []
    for a in range(lo, n):
        for b in range(a, n):
            for rest in disjoint_spans(n, b + 1):
                yield [(a, b)] + rest


def model_splice(mut):
    cases = 0
    for n in range(6):
        tokens = [("src", i) for i in range(n)]
        for spans in disjoint_spans(n):
            for sizes in itertools.product((0, 1, 2), repeat=len(spans)):
                cases += 1
                full = [(a, b, [("gen", k, j) for j in range(size)])
                        for k, ((a, b), size) in enumerate(zip(spans, sizes))]
                want = []                                    # oracle: per-index ownership
                for i in range(n):
                    owner = next((s for s in full if s[0] <= i <= s[1]), None)
                    if owner is None:
                        want.append(tokens[i])
                    elif owner[0] == i:
                        want.extend(owner[2])
                got = splice(tokens, full, mut)
                if got != want:
                    return cases, f"n={n} spans={spans} sizes={sizes}: {got}"
    return cases, None


# Evaluation order: CreateMacroCallTree post-order, IsMacroCallReadyForEval.
def trees(n):
    """Parent arrays; node 0 is the root."""
    return itertools.product(*([(-1,)] + [range(i) for i in range(1, n)]))


def kids_of(parents):
    kids = [[] for _ in parents]
    for i, p in enumerate(parents[1:], 1):
        kids[p].append(i)
    return kids


def post_order(kids, node=0):
    for k in kids[node]:
        yield from post_order(kids, k)
    yield node


def drivers(kids, mut):
    """Single-thread: one pass in list order. Multi-thread: repeated polling in any order."""
    n = len(kids)
    yield list(range(n)) if mut == "parent_listed_first" else list(post_order(kids))
    if n <= 4:
        for order in itertools.permutations(range(n)):
            yield list(order) * n


def model_eval_order(mut):
    cases = 0
    for n in range(1, 6):
        for parents in trees(n):
            kids = kids_of(parents)
            for order, bad in itertools.product(drivers(kids, mut), itertools.product((False, True), repeat=n)):
                cases += 1
                status, out, runs = ["INIT"] * n, [None] * n, [0] * n
                for node in order:
                    if status[node] != "INIT":
                        continue
                    states = [status[k] for k in kids[node]]
                    if "FAIL" in states and mut != "ignore_failed_child":
                        status[node] = "FAIL"
                        continue
                    ready = any if mut == "any_child_ready" else all
                    if states and not ready(s == "SUCCESS" for s in states):
                        continue
                    runs[node] += 1
                    status[node] = "FAIL" if bad[node] else "SUCCESS"
                    out[node] = (node, tuple(out[k] for k in kids[node]))

                def expand(node):                            # oracle: recursive evaluation
                    sub = [expand(k) for k in kids[node]]
                    return None if bad[node] or None in sub else (node, tuple(sub))
                for node in range(n):
                    want = expand(node)
                    if (status[node] == "SUCCESS") != (want is not None) or runs[node] > 1 or \
                            (want is not None and out[node] != want):
                        return cases, f"tree {parents} failing {bad}: node {node} {status[node]} {out[node]}"
                    if status[node] == "INIT":
                        return cases, f"tree {parents} failing {bad}: node {node} never settled"
    return cases, None


# Hygiene: macroContextParent, collectParentMacroName, CheckParentContext.
def model_parent_context(mut):
    cases = 0
    for n in range(1, 6):
        for parents in trees(n):
            for interp in itertools.product((False, True), repeat=n):
                ctx = [None] * n                             # parentMacroCall as assigned on creation
                for i in range(1, n):
                    p = parents[i]
                    ctx[i] = ctx[p] if interp[p] and mut != "interpolation_opens_scope" else p
                for names in itertools.product("AB", repeat=n):
                    cases += 1
                    for i in range(n):
                        want, p = [], parents[i]             # oracle: walk the syntactic tree
                        while p != -1:
                            if not interp[p]:
                                want.append(names[p])
                            p = parents[p]
                        want.reverse()
                        got, p = [], ctx[i]                  # worker message: root..parent
                        while p is not None:
                            got.append(names[p])
                            p = None if mut == "immediate_parent_only" else ctx[p]
                        if mut != "leaf_to_root_order":
                            got.reverse()
                        if got != want:
                            return cases, f"{parents} interp={interp} names={names}: node {i} sees {got}, not {want}"
                        for name in "AB":                    # native traversal agrees with worker list
                            p = ctx[i]
                            while p is not None and names[p] != name:
                                p = ctx[p]
                            if (p is not None) != (name in want):
                                return cases, f"{parents}: native/worker disagree on {name}"
    return cases, None


def native_messages(kids, names, items, node, name):
    """MacroCall.cj TraverseMacroNode."""
    out = [(name, items[node])] if names[node] == name else []
    for k in kids[node]:
        out += native_messages(kids, names, items, k, name)
    return out


def worker_messages(kids, names, items, node, name, mut=None):
    """MacroEvalMsgSerializer.cj CollectChildMessages, then the name filter."""
    def collect(i):
        for k in kids[i]:
            if items[k]:
                yield names[k], items[k]
            if mut != "direct_children_only":
                yield from collect(k)
    start = 0 if mut == "collect_from_tree_root" else node
    return [m for m in collect(start) if m[0] == name]


def message_cases(max_nodes):
    for n in range(1, max_nodes + 1):
        for parents in trees(n):
            for names in itertools.product("AB", repeat=n):
                for filled in itertools.product((0, 1), repeat=n):
                    yield parents, kids_of(parents), names, [(f"i{i}",) if f else () for i, f in enumerate(filled)]


def model_child_messages(mut):
    cases = 0
    for parents, kids, names, items in message_cases(4):
        for node in range(len(names)):
            below, todo = set(), list(kids[node])            # oracle: strict descendants
            while todo:
                k = todo.pop()
                below.add(k)
                todo += kids[k]
            for name in "AB":
                named = [k for k in below if names[k] == name]
                if names[node] == name or any(not items[k] for k in named):
                    continue                                 # outside the agreed domain, see FIND
                cases += 1
                worker = worker_messages(kids, names, items, node, name, mut)
                if sorted(worker) != sorted((name, items[k]) for k in named):
                    return cases, f"{parents} {names}: node {node} asks {name}, gets {worker}"
                if worker != native_messages(kids, names, items, node, name):
                    return cases, f"{parents} {names}: native and worker order differ"
    return cases, None


# MacroExpansionCache.cj keyField, Lookup, Store, Clear.
def model_cache_key(mut):
    words = ["".join(w) for n in range(3) for w in itertools.product("a1:", repeat=n)]
    seen, cases = {}, 0
    for fields in itertools.product(words, repeat=3):
        cases += 1
        key = "".join(f if mut == "no_length_prefix" else f"{len(f)}:{f}" for f in fields)
        if seen.setdefault(key, fields) != fields:
            return cases, f"{fields} and {seen[key]} share key {key!r}"
    return cases, None


def model_cache_state(mut):
    """Two slots, three keys, one library whose rebuild changes what a key expands to.
    begin(c) misses and records generation/version; end(c) stores that call.
    Calls "x" and "X" are concurrent calls with the same key."""
    ops = [("begin", k) for k in "xXyz"] + [("end", k) for k in "xXyz"] + [("clear",), ("rebuild",)]
    cases = 0
    for seq in itertools.product(ops, repeat=6):
        if seq[0][0] != "begin":
            continue
        cases += 1
        entries, slots, nxt, gen, lib, calls = {}, ["", ""], 0, 0, 1, {}
        for op in seq:
            if op[0] == "begin":
                name = op[1].lower()
                key = (name, 0 if mut == "version_not_in_key" else lib)
                if key in entries:
                    if entries[key][0] != (name, lib):
                        return cases, f"{seq}: hit returns {entries[key][0]} under library {lib}"
                else:
                    calls[op[1]] = (key, gen, lib)
            elif op[0] == "end" and op[1] in calls:
                key, call_gen, call_lib = calls.pop(op[1])
                if call_lib != lib and mut != "no_version_recheck":
                    continue
                if call_gen != gen and mut != "no_generation_check":
                    continue
                if key in entries and mut != "no_duplicate_check":
                    continue
                if slots[nxt] and mut != "no_eviction":
                    entries.pop(slots[nxt], None)
                slots[nxt], nxt = key, (nxt + 1) % 2
                # a macro run that straddles a rebuild yields the new library's output
                entries[key] = ((key[0], lib), call_gen)
            elif op[0] == "clear":
                gen, entries, slots, nxt = gen + 1, {}, ["", ""], 0
            elif op[0] == "rebuild":
                lib += 1
            live = [s for s in slots if s]
            if len(entries) > 2 or sorted(live) != sorted(entries):
                return cases, f"{seq}: slots {live} vs entries {sorted(entries)}"
            for key, (value, stored_gen) in entries.items():
                if stored_gen != gen:
                    return cases, f"{seq}: entry from cleared generation {stored_gen}"
                if key[1] and value != key:
                    return cases, f"{seq}: key {key} holds {value}"
    return cases, None


# MacroEvaluation.cj ReEvalAfterEvalMacroCalls, hasMacroCallInTokens.
ANNOTATION = "A"


def reeval_rounds(emits, tokens, mut=None, cap=12):
    """Rounds until no macro call is left in the output, or None at the cap."""
    rounds = 0
    while any(t != ANNOTATION or mut == "annotation_echo_counts" for t in tokens):
        if rounds == cap:
            return None, tokens
        if mut == "single_round" and rounds == 1:
            break
        tokens = frozenset(x for t in tokens for x in ((t,) if t == ANNOTATION else emits[t]))
        rounds += 1
    return rounds, tokens


def emission_graphs():
    subsets = [frozenset(s) for r in range(4) for s in itertools.combinations(range(3), r)]
    for emits in itertools.product(subsets, repeat=3):
        reach = [set(e) for e in emits]                      # oracle: transitive closure
        for k, i in itertools.product(range(3), repeat=2):
            if k in reach[i]:
                reach[i] |= reach[k]
        for start in subsets:
            for extra in ((), (ANNOTATION,)):
                live = set(start).union(*(reach[s] for s in start)) if start else set()
                yield emits, start | set(extra), any(k in reach[k] for k in live)


def model_reeval(mut):
    cases = 0
    for emits, start, cyclic in emission_graphs():
        if cyclic:
            continue                                         # see FIND: no bound in production
        cases += 1
        rounds, left = reeval_rounds(emits, start, mut)
        if rounds is None or rounds > 3:
            return cases, f"emits={[sorted(e) for e in emits]} start={sorted(map(str, start))}: rounds={rounds}"
        if left - {ANNOTATION}:
            return cases, f"emits={[sorted(e) for e in emits]}: {sorted(left)} left unexpanded"
    return cases, None


def proof2():
    print("== Proof 2: macro expansion ==")
    prove("P2.1 token codec keeps kind, text, delimiter and End; escape shift is idempotent", model_token_codec,
          ["no_escape_shift", "swap_line_column", "drop_raw_delimiter"])
    prove("P2.2 splicing keeps every token outside a call span, once and in order", model_splice,
          ["keep_call_head", "resume_at_end_index", "drop_tail_part"])
    prove("P2.3 children settle before parents, each call runs once, failure propagates", model_eval_order,
          ["parent_listed_first", "ignore_failed_child", "any_child_ready"])
    prove("P2.4 parent context is the enclosing macro chain, interpolation is transparent", model_parent_context,
          ["interpolation_opens_scope", "immediate_parent_only", "leaf_to_root_order"])
    prove("P2.5 child messages come only from descendants (agreed native/worker domain)", model_child_messages,
          ["collect_from_tree_root", "direct_children_only"])
    prove("P2.6 length-prefixed cache key is injective", model_cache_key, ["no_length_prefix"])
    prove("P2.7 expansion cache: ring and map agree, no stale library or generation", model_cache_state,
          ["version_not_in_key", "no_version_recheck", "no_generation_check", "no_duplicate_check", "no_eviction"])
    prove("P2.8 re-evaluation ends when the emission graph is acyclic", model_reeval,
          ["annotation_echo_counts", "single_round"])


# -------------------------------------------------------- Proof 3: incremental
# incremental_compilation/src/RevisionTable.cj, transcribed statement by statement.
class Cycle(Exception):
    pass


class Memo:
    __slots__ = ("value", "changed", "verified", "reads", "compute")

    def __init__(self, compute):
        self.value, self.changed, self.verified, self.reads, self.compute = 0, 0, 0, [], compute


class Engine:
    def __init__(self, mut=None):
        self.mut, self.revision, self.inputs, self.queries = mut, 0, {}, {}
        self.active, self.computed = [], 0

    def set_input(self, key, value):
        old = self.inputs.get(key)
        if old is None or (old[0] != value and self.mut != "input_change_not_stamped") or \
                self.mut == "input_always_stamped":
            self.inputs[key] = (value, self.revision)
        else:
            self.inputs[key] = (value, old[1])

    def changed_at(self, key):
        return self.inputs[key][1] if key in self.inputs else self.queries[key].changed

    def evaluate(self, key, depth=0):
        if key in self.inputs:
            return self.inputs[key][0]
        if key in self.active and self.mut != "no_active_stack":
            raise Cycle(key)
        if depth > 40:
            raise Diverge(f"query {key}")
        memo = self.queries[key]
        if memo.verified == self.revision:
            return memo.value
        stale = memo.verified == 0
        if not stale and self.mut != "trust_old_memo":
            for dep in memo.reads:
                if self.mut != "check_direct_stamps_only":
                    self.evaluate(dep, depth + 1)
                if self.changed_at(dep) > memo.verified:
                    stale = True
                    break
        if not stale:
            memo.verified = self.revision
            return memo.value
        self.active.append(key)
        reads = []

        def get(dep):
            value = self.evaluate(dep, depth + 1)
            reads.append(dep)
            return value
        try:
            value = memo.compute(get)
        finally:
            self.active.pop()
        self.computed += 1
        if memo.verified == 0 or memo.value != value:
            memo.value = value
            if memo.verified == 0 or self.mut != "output_change_not_stamped":
                memo.changed = self.revision
        if not memo.reads or self.mut != "keep_first_read_set":
            memo.reads = reads
        memo.verified = self.revision
        return memo.value


def formula(kind, a, b):
    if kind == "sum":
        return lambda get: get(a) + 2 * get(b)
    if kind == "and":
        return lambda get: int(get(a) > 0) & int(get(b) > 0)     # frequent early cutoff
    return lambda get: get(b) + 1 if get(a) else 0               # read set depends on values


def query_programs():
    levels, names = [], ["i0", "i1"]
    for q in ("q0", "q1", "q2"):
        both = list(itertools.combinations(names, 2))
        levels.append([(k, a, b) for k in ("sum", "and") for a, b in both] +
                      [("cond", a, b) for a, b in itertools.permutations(names, 2)])
        names.append(q)
    return itertools.product(*levels)


def model_queries(mut):
    cases = 0
    steps = [(v, t) for v in itertools.product((0, 1), repeat=2) for t in ("q1", "q2")]
    for program in query_programs():
        fns = {f"q{i}": formula(*spec) for i, spec in enumerate(program)}
        truth = {}
        for values in itertools.product((0, 1), repeat=2):       # oracle: no memo at all
            env = {"i0": values[0], "i1": values[1]}

            def fresh(key):
                return env[key] if key in env else fns[key](fresh)
            for q in ("q1", "q2"):
                truth[values, q] = fresh(q)
        for s1, s2 in itertools.product(steps, repeat=2):
            cases += 1
            engine = Engine(mut)
            engine.queries = {q: Memo(f) for q, f in fns.items()}
            last = None
            for values, target in (((0, 1), "q2"), s1, s2):
                engine.revision += 1
                engine.set_input("i0", values[0])
                engine.set_input("i1", values[1])
                before = engine.computed
                got = engine.evaluate(target)
                if got != truth[values, target]:
                    return cases, f"{program} steps {s1}{s2}: {target}={got}, fresh {truth[values, target]}"
                if last == (values, target) and engine.computed != before:
                    return cases, f"{program}: recomputed with unchanged inputs"
                last = values, target
    return cases, None


def model_query_cycles(mut):
    cases = 0
    for bits in range(512):
        cases += 1
        reads = [[j for j in range(3) if bits >> (3 * i + j) & 1] for i in range(3)]
        reach = [set(r) for r in reads]
        for k, i in itertools.product(range(3), repeat=2):
            if k in reach[i]:
                reach[i] |= reach[k]
        want = any(k in reach[k] for k in reach[0] | {0})
        engine = Engine(mut)
        engine.revision = 1
        engine.queries = {i: Memo(lambda get, i=i: sum(get(j) for j in reads[i])) for i in range(3)}
        try:
            engine.evaluate(0)
            got = False
        except Cycle:
            got = True
        except Diverge as e:
            return cases, f"reads {reads}: {e} recurses without report"
        if got != want or engine.active:
            return cases, f"reads {reads}: cycle reported {got}, expected {want}"
    return cases, None


# PollutionAnalyzer.cj PolluteBodyOfDecl / PolluteAPIOfDecl / PolluteCHIROptAffectDecl.
NONE, API, BODY, INLINED = range(4)     # how user u refers to d; INLINED is a body use CHIR inlined


def polluted_by(uses, untyped, changed, api_change, mut):
    body_seen, api_seen, dirty = set(), set(), set()

    def users(d, *kinds):
        return [u for u in range(3) if uses[u][d] in kinds]

    def body(d):
        if d in body_seen:
            return
        body_seen.add(d)
        dirty.add(d)
        if d in untyped and mut != "inferred_type_ignored":
            api(d)
        if mut != "chir_inlining_ignored":
            for u in users(d, INLINED):
                body(u) if mut != "chir_inlining_one_level" else dirty.add(u)

    def api(d):
        if d in api_seen:
            return
        api_seen.add(d)
        dirty.add(d)
        for u in users(d, BODY, INLINED):
            if mut != "body_users_ignored":
                body(u)
        for u in users(d, API):
            api(u) if mut != "api_users_one_level" else dirty.add(u)

    body(changed)
    if api_change:
        api(changed)
    return dirty


def artifacts(uses, untyped, sig, src):
    """Oracle: value of every compiled decl, by iterated hashing over its real inputs."""
    api, art = [0, 0, 0], [0, 0, 0]
    for _ in range(4):
        api = [hash((d, sig[d], tuple(api[x] for x in range(3) if uses[d][x] == API),
                     (src[d], tuple(api[x] for x in range(3) if uses[d][x] >= BODY)) if d in untyped else None))
               for d in range(3)]
    for _ in range(4):
        art = [hash((src[d], api[d], tuple(api[x] for x in range(3) if uses[d][x]),
                     tuple(art[x] for x in range(3) if uses[d][x] == INLINED))) for d in range(3)]
    return art


def model_pollution(mut):
    cases = 0
    for e in itertools.product(range(4), repeat=6):
        uses = ((0, e[0], e[1]), (e[2], 0, e[3]), (e[4], e[5], 0))
        for untyped in ((), (0,), (1,), (0, 1), (0, 1, 2)):
            old = artifacts(uses, untyped, (0, 0, 0), (0, 0, 0))
            for api_change in (False, True):                     # decl 0 changes, by symmetry
                cases += 1
                new = artifacts(uses, untyped, (int(api_change), 0, 0), (1, 0, 0))
                dirty = polluted_by(uses, untyped, 0, api_change, mut)
                stale = [d for d in range(3) if old[d] != new[d] and d not in dirty]
                if stale:
                    return cases, f"uses={uses} untyped={untyped} api_change={api_change}: {stale} reused stale"
    return cases, None


def model_rollback_gate(mut):
    """IncrementalScopeAnalysis: reuse only when nothing outside the decl graph moved."""
    names = ("version", "args", "specs", "aliases", "cjo", "closure_out")
    cases = 0
    for bits in itertools.product((False, True), repeat=len(names)):
        cases += 1
        differs = dict(zip(names, bits))
        reuse = not any(differs[n] for n in names if mut != f"ignore_{n}")
        # oracle: the cached artifact is a function of each environment component
        cached, wanted = tuple(0 for _ in names), tuple(int(b) for b in bits)
        if reuse != (cached == wanted):
            return cases, f"reuse={reuse} although {[n for n in names if differs[n]]} differ"
    return cases, None


# CGUObjectCache.cj CGUObjectManifest and CommitPendingCGUEntries.
HEADER = b"CGUM"


def encode_manifest(splits, entries):
    return HEADER + struct.pack("<QI", splits, len(entries)) + \
        b"".join(struct.pack("<QQQ", i, *entries[i]) for i in sorted(entries))


def decode_manifest(buf, mut=None):
    if len(buf) < len(HEADER) + 12 or buf[:len(HEADER)] != HEADER:
        return None
    splits, count = struct.unpack_from("<QI", buf, len(HEADER))
    pos, entries = len(HEADER) + 12, {}
    if splits == 0 or splits > 2**63 - 1:
        return None
    if mut != "no_count_bound" and (count > splits or count > (len(buf) - pos) // 24):
        return None
    for _ in range(count):
        idx, hi, lo = struct.unpack_from("<QQQ", buf, pos)
        pos += 24
        if (idx >= splits and mut != "no_index_bound") or (idx in entries and mut != "no_duplicate_check"):
            return None
        entries[idx] = (hi, lo)
    if pos != len(buf) and mut != "allow_trailing_bytes":
        return None
    return splits, entries


def model_manifest(mut):
    cases = 0
    for splits in (1, 2, 3):
        for picks in itertools.product((None, (0, 5), (2**64 - 1, 1)), repeat=splits):
            entries = {i: h for i, h in enumerate(picks) if h}
            good = encode_manifest(splits, entries)
            cases += 1
            if decode_manifest(good, mut) != (splits, entries):
                return cases, f"round trip of {entries} fails"
            damaged = [good[:cut] for cut in range(len(good))] + [good + b"\0", good + b"\0" * 24] + \
                      [good[:p] + bytes([v]) + good[p + 1:] for p in range(len(good)) for v in (0, 1, 2, 3, 255)]
            for buf in damaged:
                cases += 1
                try:
                    got = decode_manifest(buf, mut)
                except struct.error:
                    return cases, f"{len(buf)}-byte input read past its end"
                if got is None:
                    continue
                if any(i >= got[0] for i in got[1]):
                    return cases, f"index outside {got[0]} splits accepted: {sorted(got[1])}"
                if len(encode_manifest(*got)) != len(buf):
                    return cases, f"{len(buf)}-byte input decodes to {len(got[1])} entries"
    return cases, None


def model_commit(mut):
    """Crash after every filesystem step; a manifest on disk never names a missing object."""
    cases, choices = 0, list(itertools.product((None, "a", "b"), repeat=2))
    for old, pend, same_split, write_ok in itertools.product(choices, choices, (True, False), (True, False)):
        old_m = {i: h for i, h in enumerate(old) if h}
        new = {i: h for i, h in enumerate(pend) if h}
        merged = {**(old_m if same_split or mut == "merge_across_splits" else {}), **new}
        stale = [(i, h) for i, h in old_m.items()
                 if merged.get(i) != h or (mut == "delete_same_hash" and i in new)]
        write = [("manifest", merged)] if write_ok else []
        drops = [("drop", s) for s in stale] if write_ok or mut == "delete_after_failed_write" else []
        steps = drops + write if mut == "delete_before_manifest" else write + drops
        for crash in range(len(steps) + 1):
            cases += 1
            disk, manifest = set(old_m.items()) | set(new.items()), old_m
            for op, arg in steps[:crash]:
                if op == "manifest":
                    manifest = arg
                else:
                    disk.discard(arg)
            where = f"old={old_m} pending={new} crash after {crash}/{len(steps)}"
            if not set(manifest.items()) <= disk:
                return cases, f"{where}: manifest names missing objects"
            if manifest is merged and not same_split and manifest != new:
                return cases, f"{where}: entries of another partition kept"
    return cases, None


def proof3():
    print("== Proof 3: incremental compilation ==")
    prove("P3.1 memoized queries equal a from-scratch evaluation, no-op edits recompute nothing", model_queries,
          ["check_direct_stamps_only", "input_change_not_stamped", "keep_first_read_set", "trust_old_memo",
           "output_change_not_stamped", "input_always_stamped"])
    prove("P3.2 a query cycle is reported exactly when one is reachable", model_query_cycles, ["no_active_stack"])
    prove("P3.3 every decl whose artifact changes is invalidated", model_pollution,
          ["inferred_type_ignored", "chir_inlining_ignored", "chir_inlining_one_level", "body_users_ignored",
           "api_users_one_level"])
    prove("P3.4 any environment change forces a rollback", model_rollback_gate,
          [f"ignore_{n}" for n in ("version", "args", "specs", "aliases", "cjo", "closure_out")])
    prove("P3.5 manifest codec round-trips and rejects damaged input", model_manifest,
          ["no_count_bound", "no_index_bound", "no_duplicate_check", "allow_trailing_bytes"])
    prove("P3.6 a crash during commit leaves no dangling manifest entry", model_commit,
          ["delete_before_manifest", "delete_after_failed_write", "merge_across_splits", "delete_same_hash"])


# ------------------------------------------------------------------- Findings
ESCAPE = [("\\", "\\\\"), ("\n", "\\n"), ("|", "\\p"), (",", "\\c"), (";", "\\s"), ("#", "\\h")]


def escape_field(text):
    for raw, enc in ESCAPE:
        text = text.replace(raw, enc)
    return text


def unescape_field(text):
    for raw, enc in reversed(ESCAPE):
        text = text.replace(enc, raw)
    return text


def findings():
    print("== Source discrepancies (model only, cjcj was not executed) ==")
    words = ["".join(w) for n in range(4) for w in itertools.product("\\npa,", repeat=n)]
    lost = [w for w in words if unescape_field(escape_field(w)) != w]
    if lost:
        w = min(lost, key=len)
        find("F1 text macro protocol: unescapeField is not the inverse of escapeField", [
            f"{len(lost)} of {len(words)} strings over {{\\,n,p,a,comma}} up to length 3 change; "
            f"{w!r} -> {escape_field(w)!r} -> {unescape_field(escape_field(w))!r}",
            "macro/src/MacroEvalMsgSerializer.cj:35-43; sequential replacement, the doubled backslash is undone last"])
    encoded = ",".join(map(escape_field, [""]))
    decoded = [] if not encoded else [unescape_field(p) for p in encoded.split(",")]
    if decoded != [""]:
        find("F2 text macro protocol: a list holding one empty string decodes as an empty list", [
            "[''] -> '' -> []; macro/src/MacroEvalMsgSerializer.cj:112-133"])
    buf = next(iter(flat_buffers()))
    vec, wire = 28, 3                                            # vector of 2, 1-based index 3
    padded = buf + struct.pack("<I", 99)
    if rd(padded, "<I", vec) < wire and rd(padded, "<I", vec + 4 * wire) == 99:
        find("F3 GetFormatExprByIndex has no upper bound on the expression index", [
            "index 3 of a 2-element vector reads the next word of the buffer instead of failing",
            "modules/src/CjoSignatureMaterializer.cj:363-367; LoadFlatExprRaw, LoadType and SlotForWire do check",
            "needs a malformed .cjo; reads stay inside the buffer"])
    graphs = [(e, s) for e, s, cyclic in emission_graphs() if cyclic]
    endless = sum(reeval_rounds(e, s)[0] is None for e, s in graphs)
    if endless:
        find("F4 macro re-evaluation has no round or depth limit", [
            f"{endless} of {len(graphs)} cyclic emission graphs never settle, smallest: a macro that emits itself",
            "macro/src/MacroEvaluation.cj:1463-1469; no limit found in MacroEvaluation, MacroCallResolve, MacroExpansion"])
    token = (IDENT, "a\0b", (3, 9, 1), 4, 0, 0)
    got = decode_tokens(encode_tokens([token]))[0]
    if got != token:
        find("F5 token codec rewrites NUL bytes and recomputes End", [
            f"{token[1]!r} -> {got[1]!r}, End column {token[3]} -> {got[3]}",
            "macro/src/TokenSerialization.cj:64-78, 85-100 (NUL), 133-166 (End = Begin + columns)",
            "End only ever moves by columns (basic/src/Position.cj:161-183), so by reading, not modelled:",
            "a token spanning lines gets an End on its first line"])
    engine, memo = Engine(), {}
    engine.revision = 1

    def walk(path, content):
        engine.set_input("in:" + path, content)

        def compute(get):
            get("in:" + path)
            memo[path] = f"walk({content})"
            return content
        engine.queries.setdefault("walk:" + path, Memo(None)).compute = compute
        engine.evaluate("walk:" + path)
        return memo[path]
    first, second = walk("a.cj", 1), walk("a.cj", 2)
    if first == second:
        find("F6 two files with one filePath in a single walk share the first file's result", [
            f"contents 1 and 2 give {first} and {second}: the memo is already verified in this revision",
            "incremental_compilation/src/ASTCacheCalculator.cj:456-470, RevisionTable.cj:179-181",
            "the uniqueness test at :345-353 looks at fileName and only selects the parallel path;",
            "whether a driver can pass duplicate paths was not established"])
    total = differ = 0
    for parents, kids, names, items in message_cases(3):
        for name in "AB":
            total += 1
            # GetChildMessagesFromMacroContext returns early for a call without children
            native = native_messages(kids, names, items, 0, name) if kids[0] else []
            differ += native != worker_messages(kids, names, items, 0, name)
    if differ:
        find("F7 child messages differ between in-process and worker expansion", [
            f"{differ} of {total} small trees: in-process adds the asking macro itself and calls without items",
            "macro/src/MacroCall.cj:565-572, 652-667 vs macro/src/MacroEvalMsgSerializer.cj:333-341"])
    try:
        TypeReader([{"kind": TUPLE, "name": "", "args": [1], "bounds": []}], None).load(1)
    except Diverge:
        find("F8 a non-generic type entry that refers to itself makes LoadType recurse without end", [
            "modules/src/CjoTypeLoader.cj:263-275 loads arguments before CacheType; only SetGenericTy caches first",
            "SaveType cannot produce this (P1.1); needs a malformed .cjo"])


def main():
    proof1()
    proof2()
    proof3()
    findings()
    print(f"== {len(FAILS)} failures, {len(FINDS)} findings, {time.time() - T0:.1f}s ==")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
