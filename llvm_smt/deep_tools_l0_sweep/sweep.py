"""SSA for the residual constructor/Unit subset. IDs follow remaining.json order."""

import json
import re

import z3 as z
from z3 import And, BitVec, BitVecVal, Bool, BoolVal, If, Implies, Int, Not, Or

from inventory import HERE, sc
from vc import Source, results

# Independent class invariants. Values denote counts, presence bits, flags
# or the signed sentinel itself. Only direct field initializers are admitted.
DEFAULTS = {
    0: ("paths", 0),
    1: ("totalLines", 0),
    10: ("isDyLib", 0),
    12: ("graph", 0),
    35: ("__isExperimental", 0),
    36: ("tid", 0),
    37: ("pkgCommand", 0),
    41: ("isTest", 1),
    42: ("isCrossCompile", 0),
    43: ("enabledFeatures", 0),
    46: ("dependencies", 0),
    47: ("operations", 0),
    49: ("wasmJsAssets", 0),
    50: ("scripts", 0),
    57: ("isPkgConfig", 1),
    88: ("day", 0),
    89: ("precision", 0),
    94: ("toposort", 0),
    100: ("typeParameters", 0),
    101: ("keyValues", 0),
    102: ("typeParameters", 0),
    103: ("value", 0),
    104: ("gconfig", 0),
    105: ("defValue", 0),
    106: ("typeParameters", 0),
    111: ("documents", 0),
    112: ("contentLength", -1),
}


def default(s, id, i):
    assert not s.body
    field, want = DEFAULTS[i]
    owner = s.name.split(".")[0]
    prefix = re.split(r"\b(?:class|struct) " + owner + r"\b", s.prefix)[-1]
    (raw,) = re.findall(r"(?m)^    (?:\w+ )*(?:let|var) " + field + r"\b[^=\n]*=\s*([^\n]+)", prefix)
    raw = raw.strip()
    if raw in ["false", "true", "None", '""', "[]"]:
        value = int(raw == "true")
    elif re.fullmatch(r"(?:ArrayList|HashMap|HashSet)(?:<.*>)?\(\)", raw):
        value = 0
    else:
        value = int(raw)
    init = BitVecVal(value, 64)
    # After allocation, arbitrary storage must be overwritten even on an
    # immediate normal exit. A dropped initializer exposes stale state.
    old = BitVec("prior", 64)
    s.check(
        id,
        True,
        init,
        old,
        lambda out: out == want,
        field + " initial state = " + str(want),
        "omit " + field + " initialization",
    )


def fields(s, id, params):
    # Lower primary let/var parameters to simultaneous field writes and
    # replay explicit direct assignments in order. Supplied-argument path.
    names = [name for _, name in params]
    assert len(names) == len(set(names)), (id, names)
    args = {name: BitVec("arg_" + name, 64) for name in names}
    writes = [(name, name) for kind, name in params if kind]
    for dest, ref in re.findall(r"\bthis\.(\w+)\s*=\s*(\w+)\s*(?=\n|$)", s.raw):
        if ref in args:
            writes.append((dest, ref))
    want = [n for n in names if any(d == n for d, _ in writes)]
    assert want and set(want) == set(d for d, _ in writes)
    # An arbitrary selector checks all projections including noninterference
    # with an unrelated slot. Opaque identity handles carry no arithmetic.
    k = Int("slot")
    old = BitVec("old", 64)

    def lower_stores(seq):
        out = old
        for d, r in seq:
            out = If(k == want.index(d), args[r], out)
        return out

    def post(out):
        return And(
            Implies(Or(k < 0, k >= len(want)), out == old),
            *[Implies(k == j, out == args[n]) for j, n in enumerate(want)],
        )

    s.check(
        id,
        True,
        lower_stores(writes),
        lower_stores(writes[:-1]),
        post,
        f"{len(want)} supplied field projections and frame",
        "drop write to " + writes[-1][0],
    )


def sweep():
    rows = json.loads((HERE / "remaining.json").read_text())
    for i, row in enumerate(rows):
        s = Source(row["file"], row["qualified"], row["line"])
        assert row["signature"] == s.row["signature"] and row["level"] in ["L0", "L1"] and row["has_body"]
        id = "sweep_%03d_%s" % (i, s.name.replace(".", "_"))
        if i in DEFAULTS:
            default(s, id, i)
        elif s.row["kind"] == "func" and s.body in ("", "return"):
            assert s.header.strip().endswith("Unit")
            # Unit CFG: the only possible terminator is return or fallthrough.
            # A throw in its place must break total normal return. In
            # particular neither lazy assertion callback is evaluated.
            entry = Bool("entry")
            op = s.body or "fallthrough"

            def cfg(op):
                return (
                    And(entry, BoolVal(op in ("fallthrough", "return"))),
                    And(entry, BoolVal(op == "throw")),
                    And(entry, BoolVal(op == "invoke")),
                )

            s.check(
                id,
                entry,
                cfg(op),
                cfg("invoke" if s.name == "assertion" else "throw"),
                lambda normal, exc, call: And(normal, Not(exc), Not(call)),
                op + " to Unit without callbacks or exception",
                "force lazy argument" if s.name == "assertion" else "replace " + op + " with throw",
            )
        elif s.name == "getOSPageSize":
            factor = int(s.find(r"return (\d+)\.0 \* K_BYTE")[1])
            unit = int(re.search(r"const K_BYTE: Float64 = (\d+)\.0", s.prefix)[1])
            s.check(
                id,
                True,
                BitVecVal(factor * unit, 64),
                BitVecVal(factor + unit, 64),
                lambda n: n == 4096,
                "exact integral Float64 page size in bytes",
                "multiply to add",
            )
        elif s.body.startswith("super("):
            msg = s.find(r"^super\((.*)\)$")[1]
            # String lengths compose by addition (UTF-8 bytes). Parameter
            # renderings are opaque and may contain arbitrary code points.
            if msg.startswith('"'):
                parts = re.split(r"\$\{(\w+)\}", msg[1:-1].replace("\\n", "\n"))
                length = sum(len(p.encode()) for p in parts[::2])
                refs = parts[1::2]
            else:
                length = 0
                refs = [msg]
            values = [Int("bytes_" + n) for n in refs]
            assert all(re.search(r"\b" + n + ":", s.header) for n in refs)
            size = z.IntVal(length) + sum(values)
            s.check(
                id,
                And(*[v >= 0 for v in values]),
                size,
                z.IntVal(0),
                lambda n: And(
                    n >= sum(values), n >= length, n == values[0] if length == 0 else n > sum(values)
                ),
                "base exception retains rendered payload bytes",
                "replace super argument with empty string",
            )
        elif i in (54, 98, 110):
            lhs, ctor, arg = {
                54: ("this.value", "asObject", "json"),
                98: ("_value", "Default", "default"),
                110: ("scanner", "Scanner", "expr"),
            }[i]
            m = s.find(r"^([.\w]+) = (\w+)\.(\w+)\(\)$" if i == 54 else r"^([.\w]+) = (\w+)\((\w+)\)$")
            read, op = (m[2], m[3]) if i == 54 else (m[3], m[2])
            assert m[1] == lhs and op == ctor
            inp = BitVec("input", 64)
            f = z.Function(ctor, inp.sort(), inp.sort())
            s.check(
                id,
                True,
                f({arg: inp}[read]),
                f(~inp),
                lambda out: out == f(inp),
                lhs + " receives " + ctor + " of supplied argument",
                "substitute different input",
            )
        else:
            assert s.row["kind"] == "primary init"
            # The last parameter list is the constructor itself. In cjmp.cj
            # the extractor span begins with an earlier static initializer.
            t, _ = sc.lex(s.header)
            pairs = sc.delimiters(t)
            assert t[-1] == ")"
            left = pairs[len(t) - 1]
            assert t[left - 1] == s.name.split(".")[-2]
            params = []
            j = left + 1
            while j < len(t) - 1:
                if t[j] in ("(", "[", "{"):
                    j = pairs[j] + 1
                    continue
                if t[j] == ":":
                    k = j - 1 - int(t[j - 1] == "!")
                    assert sc.IDENT.fullmatch(t[k]), (id, t[k])
                    params.append((t[k - 1] if t[k - 1] in ("let", "var") else "", t[k]))
                j += 1
            assert len(params) == sum(t.count(w) for w in ["let", "var"]) + sum(not x for x, _ in params)
            fields(s, id, params)
    assert len(results) * 10 >= 9 * len(rows)
