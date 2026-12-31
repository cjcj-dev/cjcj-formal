"""AST dispatch over the entire tag domain. Children are abstracted at call boundaries."""

from core import (
    Counter,
    arms,
    bfs,
    body,
    dispatch,
    enum,
    lookup,
    one,
    pairs,
    prove,
    re,
    read,
    reject,
    require,
    solve,
    source,
    witness,
    z,
)


def kinds():
    tags = enum(read("ast/src/ASTKind.cj"), "ASTKind")
    require(len(tags) == 117, "AST domain")
    return tags


def normalized(k):
    return k.replace("TRAIL_CLOSURE", "TRAILING_CLOSURE").replace("_", "").upper()


def ast_dispatch(m, missing, types):
    tags = kinds()
    index = {normalized(k): i for i, k in enumerate(tags)}
    actual = {tags.index(k): index[t.upper()] for k, t in types.items()}
    holes = set(missing.split())
    require(holes <= set(tags) and len(types) == len(tags) - len(holes), m)
    return dispatch(actual, {i: (-1 if k in holes else i) for i, k in enumerate(tags)}, m)


BASE = "DECL CLASS_LIKE_DECL PATTERN TYPE EXPR NODE"


def make():
    ctors = arms("make")
    types = {}
    for k, code in ctors.items():
        c, arg = re.fullmatch(r"(\w+)\((.*)\)", code.strip()).groups()
        types[k] = c
        expected = {
            "PACKAGE_DECL": "Package()",
            "BUILTIN_DECL": "BuiltInType.ARRAY",
            "VAR_OR_ENUM_PATTERN": "SrcIdentifier()",
            "PRIMITIVE_TYPE_EXPR": "TypeKind.TYPE_INVALID",
        }
        require(
            arg
            == ("node.begin" if k.startswith("INVALID_") or k == "THIS_TYPE" else expected.get(k, "")),
            k,
        )
    x, y = ast_dispatch("make", BASE, types)
    require("case _ => InvalidExpr()" in body["make"], "fallback")
    invalid = kinds().index("INVALID_EXPR")
    out = z.If(y == -1, invalid, y)
    prove("concrete tag preserved", out == x, y >= 0)
    prove("abstract fallback", out == invalid, one(x, [kinds().index(k) for k in BASE.split()]))
    reject(
        "missing GLOBAL_ASM_DECL", z.And(x == kinds().index("GLOBAL_ASM_DECL"), out != invalid), tag=x
    )
    # ThisParam shares FUNC_PARAM, but CloneNode's specialized path precedes makeNode.
    # CloneNode diverts Decl before this factory. Check a parameter whose
    # dedicated constructor exists here but has no arm on the earlier route.
    front = source["make"].split("private func CloneDecl(")[1].split("CopyNodeField(")[0]
    require(
        "case _ => InvalidDecl" in front and "CloneDecl(decl, visitFunc)" in source["make"],
        "decl routing",
    )
    routed = one(x, [kinds().index(k) for k in re.findall(r"case ASTKind\.(\w+)", front)])
    tag = kinds().index("MACRO_EXPAND_PARAM")
    actual = z.If(routed, out, kinds().index("INVALID_DECL"))
    witness(
        "MacroExpandParam bypasses factory",
        z.And(x == tag, out == x, actual != out),
        {"tag": x, "factory": out, "clone": actual},
    )
    require(
        "source is ThisParam" in source["make"] and "return CloneFuncParam(param" in source["make"],
        "receiver",
    )


def copying():
    src = read("ast/src/DeclNodes.cj") + "\n" + read("ast/src/MacroNodes.cj")
    parents = pairs(r"public (?:open )?class (\w+) <: (\w+)", src)
    blocks = re.split(r"(?m)^        if \(let Some\(src\) <- \(source as (\w+)\)\)", body["copying"])[
        1:
    ]
    groups = dict(zip(blocks[::2], blocks[1::2]))
    require(len(groups) == 24, "copy guards")
    classes = list(parents) + ["Node"]

    def isa(c, p):
        while c != p and c in parents:
            c = parents[c]
        return c == p

    s, t = z.Ints("src dst")
    fields = {}
    masks = []
    for j, (base, code) in enumerate(groups.items()):
        require(re.findall(r"target as (\w+)", code) == [base], base)
        copies = re.findall(r"dst\.(\w+)\s*(?:=|\.add)", code)
        if "CopyCapturedVarsTo(dst)" in code:
            copies.append("capturedVars")
        decl = src.split("class " + base + " <:")[1].split("\n}")[0]
        declared = set(re.findall(r"public (?:mut )?(?:var|let|prop) (\w+)", decl)) - {
            "hasImplementation"
        }
        require(set(copies) <= declared and len(copies) == len(set(copies)), (base, copies, declared))
        require(
            declared - set(copies)
            == ({"isMainInvoke", "isTestEntry"} if base == "FuncDecl" else set()),
            (base, declared - set(copies)),
        )
        for dst, rhs in re.findall(r"dst\.(\w+) = (.*)", code):
            require("src." + dst in rhs or dst == "thisParam" and "CloneNode(tp" in rhs, (dst, rhs))
        fields[base] = copies
        members = [i for i, c in enumerate(classes) if isa(c, base)]
        enabled = z.And(one(s, members), one(t, members))
        masks.append(z.If(enabled, 1 << j, 0))
        prove(base + " shared guard", enabled, s == classes.index(base), s == t)
    # Superclass and subtype guards must both execute; independent bit per block.
    mask = {i: sum(1 << j for j, b in enumerate(groups) if isa(c, b)) for i, c in enumerate(classes)}
    prove("all applicable copy blocks", z.Sum(masks) == lookup(s, mask), s == t, one(s, mask))

    def step(st):
        i, pc, bits = st
        if i < 0:
            return [(n, 0, 0) for n in mask]
        if pc < len(groups):
            return [(i, pc + 1, bits | ((1 << pc) if isa(classes[i], list(groups)[pc]) else 0))]
        return []

    bfs((-1, 0, 0), step, lambda st: st[0] < 0 or st[2] == mask[st[0]] & ((1 << st[1]) - 1))
    # One iteration covers all list lengths by induction, including failed downcasts.
    n, i, out = z.Ints("length i copied")
    ok, present = z.Bools("cast_ok present")
    prove(
        "clone list prefix", z.And(out + z.If(ok, 1, 0) <= i + 1, i + 1 <= n), out >= 0, out <= i, i < n
    )
    prove("optional child survives iff cast", z.If(present, ok, False) == z.And(present, ok))
    old, new = z.Ints("old new")
    require("body.funcDecl = dst" in body["copying"], "owner link")
    prove("body rebound to clone", z.If(present, new, old) != old, present, new != old)
    reject("retain source backpointer", z.And(present, old != new), old=old, new=new)
    p = classes.index("FuncParam")
    reject(
        "only copy most derived fields",
        z.And(s == p, lookup(s, mask) != (1 << list(groups).index("FuncParam"))),
        type=s,
    )
    for flag in ("isMainInvoke", "isTestEntry"):
        before = z.Bool("src_" + flag)
        after = before if flag in fields["FuncDecl"] else z.BoolVal(False)
        require(flag not in source["copying"], flag)
        witness("FuncDecl." + flag, before != after, {"source": before, "clone": after})
    print("guarded field copies", sum(map(len, fields.values())))


def hashing():
    actions = arms("hashing")
    types = {}
    for k, code in actions.items():
        ty = re.search(r"node as (\w+)\).getOrThrow\(\)", code)[1]
        types[k] = ty
        if k not in ("EXCLAVE_EXPR", "INLINE_ASM_EXPR", "GLOBAL_ASM_DECL"):
            require("Hash" + ty + "(" in code and "whatTypeToHash: whatTypeToHash" in code, k)
    x, y = ast_dispatch(
        "hashing",
        BASE
        + """ MODIFIER MAIN_DECL MACRO_DECL CLASS_DECL INTERFACE_DECL
        EXTEND_DECL ENUM_DECL STRUCT_DECL TYPE_ALIAS_DECL PRIMARY_CTOR_DECL BUILTIN_DECL PROP_DECL
        MACRO_EXPAND_PARAM PACKAGE_DECL MACRO_EXPAND_DECL INVALID_DECL COMMAND_TYPE_PATTERN
        INVALID_PATTERN INVALID_TYPE TOKEN_PART MACRO_EXPAND_EXPR STRUCT_BODY CLASS_BODY INTERFACE_BODY
        DUMMY_BODY IMPORT_CONTENT PACKAGE FEATURE_ID FEATURES_SET FEATURES_DIRECTIVE FILE""",
        types,
    )
    require(
        "CJC_ASSERT(false)" in body["hashing"] and "SuperHash(ex.body" in body["hashing"],
        "hash fallback",
    )
    match = z.Bool("cast_matches")
    outcome = z.If(y < 0, -1, z.If(match, y, -2))
    debug = z.Bool("debug")
    prior = z.BitVec("prior", 64)
    after = z.If(y < 0, prior, z.BitVec("newHash", 64))
    prove("release default unchanged", after == prior, z.Not(debug), y < 0)
    witness(
        "CommandTypePattern direct hash",
        z.And(x == kinds().index("COMMAND_TYPE_PATTERN"), y < 0, z.Not(debug), prior == 7),
        {"tag": x, "prior": prior, "after": after},
    )
    prove("cast failure never enters handler", outcome < 0, z.Not(match))
    reject(
        "dispatch tuple to array",
        z.And(x == kinds().index("TUPLE_LIT"), y != kinds().index("ARRAY_LIT")),
        tag=x,
    )
    n, a, b = z.Ints("templates abis operands")
    for k in ("INLINE_ASM_EXPR", "GLOBAL_ASM_DECL"):
        code = actions[k]
        seq = re.findall(r"\.(templates|optionsMask|clobberAbis|operands)\b", code)
        require(
            seq
            == (
                ["templates", "optionsMask"]
                + (["clobberAbis"] if k == "INLINE_ASM_EXPR" else [])
                + ["operands"]
            ),
            k,
        )
        length = z.Sum(
            [{"templates": n, "optionsMask": 1, "clobberAbis": a, "operands": b}[e] for e in seq]
        )
        prove("ASM hash feed includes mask", length > n + b, n >= 0, a >= 0, b >= 0)
    # Congruence, not a collision-resistance claim. Keep all observed fields equal.
    for kind, fn, field in [
        ("TRY_EXPR", "TryExpr", "handlers"),
        ("QUOTE_EXPR", "QuoteExpr", "exprs"),
        ("FUNC_PARAM_LIST", "FuncParamList", "receiverModal"),
    ]:
        h = source["hashing"].split("private func Hash" + fn + "(")[1].split("\n    }")[0]
        require("Hash" + fn + "(" in actions[kind] and "." + field not in h, field)
        u, v, fixed = z.Ints("child1 child2 common")
        digest = z.Function("hash_" + fn, z.IntSort(), z.IntSort(), z.BitVecSort(64))
        fed = "." + field in h
        same_hash = digest(fixed, u if fed else 0) == digest(fixed, v if fed else 0)
        prove("unobserved " + field, same_hash, u != v)
        witness(
            "hash omits " + field,
            z.And(x == kinds().index(kind), y == x, u == 0, v == 1, same_hash),
            {"tag": x, "left": u, "right": v},
        )


def walk():
    actions = arms("walk")
    types = {}
    for k, code in actions.items():
        cast = re.findall(r"node as (\w+)", code)
        if not cast:
            require(code.strip() in ("VisitToken(node.begin)", "CJC_ASSERT(false)"), k)
        types[k] = cast[0] if cast else normalized(k)
    x, y = ast_dispatch(
        "walk",
        BASE
        + """ BUILTIN_DECL GENERIC_PARAM_DECL PACKAGE_DECL INVALID_DECL
        INVALID_PATTERN INVALID_TYPE IF_AVAILABLE_EXPR INVALID_EXPR DUMMY_BODY PACKAGE
        EXCLAVE_EXPR INLINE_ASM_EXPR GLOBAL_ASM_DECL""",
        types,
    )
    require(
        "CJC_ASSERT(false)" in actions["GENERIC"] and "case _ => ()" in body["walk"], "walk default"
    )
    # Translate nested source guards to event predicates. One loop body represents
    # arbitrary iteration idx. Separator arrays may be shorter than child arrays.
    idx = z.Int("idx")
    broken = z.Bool("broken")
    sites = []
    for k, code in actions.items():
        stack = []
        for raw in code.splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("}"):
                prior = stack.pop()
                if "else" in line:
                    stack.append(z.Not(prior))
            elif line.startswith(("if ", "while ", "for ")):
                bound = re.search(r"idx < ([\w.]+)\.size", line)
                if bound:
                    guard = idx < z.Int(bound[1])
                elif line.startswith("for "):
                    guard = z.Int(line.split(" in ")[1].split(")")[0] + ".size") > 0
                else:
                    guard = z.Bool(k + "_" + line)
                stack.append(guard)
            elif line.startswith("Visit"):
                active = z.And(z.Not(broken), idx >= 0, *stack)
                sites.append((k, line, active))
                for field in re.findall(r"(\w+\.\w+)\[idx\]", line):
                    prove("in bounds " + line, idx < z.Int(field), active)
        require(not stack, k)
    require(len(sites) == 426, "walker events")
    # Each event can be reached on some well-shaped node. Token zero, absent
    # optional child or broken node suppresses the visit at its helper boundary.
    good = z.Bool("nonzero_or_present")
    for k, line, active in sites:
        require(solve(active, good) is not None, k + line)
    prove(
        "broken/absent skip",
        z.Not(z.Or(*[z.And(active, good) for _, _, active in sites])),
        z.Or(broken, z.Not(good)),
    )
    lengths = Counter(k for k, _, _ in sites)

    def step(s):
        k, pc, visits = s
        if not k:
            return [(key, 0, 0) for key in actions]
        if pc < lengths[k]:
            return [(k, pc + 1, visits + i) for i in (0, 1)]
        return []

    bfs(("", 0, 0), step, lambda s: 0 <= s[2] <= s[1] <= lengths[s[0]])
    n, sep = z.Ints("children separators")
    prove("loop progresses", z.And(idx + 1 <= n, n - idx > n - (idx + 1)), idx >= 0, idx < n)
    reject("unguarded comma", z.And(idx >= 0, idx < n, sep >= 0, idx >= sep), i=idx, n=n, commas=sep)
    for k in ["EXCLAVE_EXPR", "INLINE_ASM_EXPR", "GLOBAL_ASM_DECL", "IF_AVAILABLE_EXPR"]:
        witness(
            "no child route " + k,
            z.And(x == kinds().index(k), y == -1, n == 1, z.Not(broken)),
            {"tag": x, "children": n, "route": y},
        )
    route = kinds().index("FUNC_PARAM_LIST")
    require(
        "pl.thisParam" not in actions["FUNC_PARAM_LIST"]
        and "for (param in pl.params)" in actions["FUNC_PARAM_LIST"],
        "receiver edge",
    )
    receiver = z.Bool("thisParam")
    witness(
        "receiver child omitted",
        z.And(x == route, y == route, receiver, n == 0),
        {"ordinaryParams": n, "thisParam": receiver},
    )
    print("guarded visitor events", len(sites))
