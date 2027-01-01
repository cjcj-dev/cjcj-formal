#!/usr/bin/env python3
"""Read-only source checks, SMT obligations and finite transition systems."""
import os
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import hashlib
import itertools as it
import json
import sys
from pathlib import Path
import re
from collections import Counter, deque
import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STDX_ROOT", "repos/cjcj-stdx"))
FORMAL = Path(os.environ.get("FORMAL_ROOT", str(HERE.parents[1])))
sys.path.insert(0, str(FORMAL / "scripts"))
import check_source_anchors as csa
PRIOR_MANIFEST = FORMAL / "tla/stdx_protocols_codecs_actors/anchors.json"
REPO = "cangjie-stdx"
class Sources(dict):
    """Require every file to be consulted by its assigned model after validation."""
    def __init__(self):
        super().__init__()
        self.used = set()
        self.assigned = {}

    def __getitem__(self, key):
        self.used.add(key)
        return super().__getitem__(key)


SRC = Sources()
COUNTS = Counter()
MODELS = {}


def check(ok, reason):
    if not ok:
        raise AssertionError(reason)


def inventory(path):
    # Recurse through every schema, including maps keyed by a source path.
    def strings(obj):
        if isinstance(obj, str):
            yield obj
        elif isinstance(obj, list):
            for x in obj:
                yield from strings(x)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                yield k
                yield from strings(v)
    return {x.removeprefix("./") for x in strings(json.loads(path.read_text()))
            if x.removeprefix("./").startswith("src/stdx/") and x.endswith(".cj")}


def baselines():
    skip = {
        HERE / "anchors.json",
        PRIOR_MANIFEST.resolve(),
        FORMAL / "tla/stdx_final_100pct/anchors.json",
        FORMAL / "tla/stdlib_stdx_tools_top_l0_symbols/anchors.json",
    }
    files = list(csa.file_baseline(FORMAL, skip))
    check(files and PRIOR_MANIFEST.is_file(), "both anchor inventories required")
    a = set().union(*(inventory(f) for f in files))
    b = inventory(PRIOR_MANIFEST)
    check(a and b, "empty baseline")
    return a, b


def declarations(data):
    # Keep line numbers, exclude block and whole-line comments and local bindings.
    src = re.sub(r"(?m)^[ \t]*/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), data, flags=re.S)
    decl = re.compile(r"^\s*(?:(?:public|private|internal|protected|open|abstract|sealed|"
                      r"static|override|mut|unsafe|foreign|operator|exclave)\s+)*"
                      r"(?:class|enum|struct|interface|macro|func|prop|const|let)\s+(\w+)")
    out = {}
    for i, line in enumerate(src.splitlines(), 1):
        m = decl.match(line)
        if m and not (line.startswith(" ") and line.lstrip().startswith("let ")):
            out.setdefault(m[1], []).append(i)
    return out


def verify_sources():
    meta = json.loads((HERE / "anchors.json").read_text())
    a, b = baselines()
    check(meta["repo"] == REPO, "wrong repository")
    new, seen, symbols = set(), set(), 0
    for item in meta["anchors"]:
        f = item["file"]
        check(f not in seen and f.startswith("src/stdx/") and f.endswith(".cj")
              and ".." not in Path(f).parts and item["repo"] == REPO, f)
        seen.add(f)
        fresh = f not in a | b
        check(fresh == item["new_to_baseline"], f"coverage drift: {f}")
        if fresh:
            new.add(f)
        raw = (ROOT / f).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == item["sha256"], f"source drift: {f}")
        decl = declarations(raw.decode())
        check(item["symbols"] and set(item["symbols"]) == set(item["lines"]), f)
        for s in item["symbols"]:
            check(item["lines"][s] in decl.get(s, []), f"{f}: declaration {s}")
            symbols += 1
        group = item["model"]
        check(group in MODELS, f"unexecuted model {group}")
        key = f.removeprefix("src/stdx/").removesuffix(".cj")
        SRC[key] = raw.decode()
        SRC.assigned[key] = group
    check(len(new) >= 50 and len(new) == meta["new_files"], "new file coverage")
    check({i["model"] for i in meta["anchors"]} == set(MODELS), "model coverage")
    print(f"anchors: {len(new)} new + {len(seen)-len(new)} supporting, {symbols} declarations"
          f" | baseline {len(a)} + source checks {len(b)} = {len(a|b)} distinct files")


def model(f):
    MODELS[f.__name__] = f
    return f


def require_source(file, *fragments):
    src = SRC[file]
    for part in fragments:
        check(part in src, f"{file}: missing {part!r}")


def prove(name, assumptions, invariant, mutant=None):
    """Refute a counterexample. A mutant must exhibit one on the same domain."""
    s = z.Solver()
    s.set(timeout=10000)
    s.add(*assumptions)
    check(s.check() == z.sat, f"{name}: empty or undecided domain")
    status = s.check(z.Not(invariant))
    if status != z.unsat:
        raise AssertionError(f"{name}: {s.model() if status == z.sat else s.reason_unknown()}")
    COUNTS["SMT"] += 1
    if mutant is not None:
        check(s.check(z.Not(mutant)) == z.sat, f"{name}: control survived or unknown")
        check(z.is_false(s.model().eval(mutant, model_completion=True)), name)
        COUNTS["rejected"] += 1
        print(f"  REJECT {name}  {s.model()!s}".replace("\n", " "))


def explore(name, start, edges, invariant, required):
    """Breadth-first closure, including stuttering edges. No depth cutoff."""
    queue, seen, labels = deque([start]), {start}, set()
    n = 0
    while queue:
        state = queue.popleft()
        check(invariant(state), (name, state))
        for label, nxt in edges(state):
            labels.add(label)
            n += 1
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    check(set(required) <= labels and len(seen) > 1, (name, labels))
    COUNTS["machines"] += 1
    COUNTS["states"] += len(seen)
    COUNTS["edges"] += n
    print(f"  {name}: {len(seen)} states, {n} transitions")


def cases(name, n):
    check(n > 0, name)
    COUNTS["cases"] += n
    print(f"  {name}: {n} cases")


def minz(a, b):
    return z.If(a < b, a, b)


def maxz(a, b):
    return z.If(a > b, a, b)


@model
def syntax():
    require_source("syntax/offset", "this.column = a.column", "this.column + a.column")
    require_source("syntax/syntax_node_impl_creator", "subPatterns.size <= 1",
                   "i < subPatterns.size - 1", "parts.add(builder.buildSpace(1))")
    require_source("syntax/ffi", "BUFFER_HEADER_SIZE: Int64 = 4", "bufferSize < BUFFER_HEADER_SIZE",
                   "flatBuf[BUFFER_HEADER_SIZE..]")
    line, col, dl, dc, el, ec = z.Ints("line col dl dc el ec")
    pre = [line > 0, col > 0, dl >= 0, dc >= 0, el >= 0, ec >= 0,
           z.Implies(dl > 0, dc >= 1), z.Implies(el > 0, ec >= 1)]

    def move(p, d):
        return p[0]+d[0], z.If(d[0] > 0, d[1], p[1]+d[1])

    def before(p, q):
        return z.Or(p[0] < q[0], z.And(p[0] == q[0], p[1] <= q[1]))

    p, d, e = (line, col), (dl, dc), (el, ec)
    child = move(p, d)
    end = move(child, e)
    flat = move(p, move(d, e))
    prove("newline reset vs additive column", pre,
          z.And(end[0] == flat[0], end[1] == flat[1], before(p, child), before(child, end)),
          end[1] == col+dc+ec)
    n, i = z.Ints("arity index")
    # 1 opening token, n children, n-1 comma/space pairs, 1 closing token.
    prove("tuple child indexing", [n >= 2, i >= 0, i < n],
          z.And(1+3*i < 3*n-1, z.Implies(i < n-1, 3*i+3 < 3*n-1),
                2+n+2*(n-1) == 3*n))
    size = z.Int("declared_size")
    prove("header slice on valid native buffers", [size >= 4, size < 2**31], size-4 >= 0)
    check([v for v in range(-1, 6) if v > 0 and v-4 < 0] == [1, 2, 3], "header gap")
    print("  FINDING syntax/ffi.cj:79,91  sizes 1..3 pass the guard but precede the slice")

    # Independent stack printer and cursor parser for the tuple-pattern fragment.
    def render(tree):
        todo, out = [tree], []
        while todo:
            x = todo.pop()
            if isinstance(x, tuple):
                children = ["("]
                for k, sub in enumerate(x):
                    if k:
                        children += [",", " "]
                    children.append(sub)
                children.append(")")
                todo.extend(reversed(children))
            else:
                out.append(x)
        return "".join(out)

    def parse(text):
        toks = list(re.finditer(r"[(),]|[^\s(),]+", text))
        index = 0

        def read():
            nonlocal index
            t = toks[index]
            index += 1
            if t[0] != "(":
                check(t[0] == "_" or t[0].isidentifier(), t)
                return t[0]
            children = [read()]
            while toks[index][0] == ",":
                comma = toks[index]
                check(t.end() < comma.start() and comma.end() < len(text), text)
                index += 1
                children.append(read())
            check(len(children) >= 2 and toks[index][0] == ")", text)
            index += 1
            return tuple(children)
        result = read()
        check(index == len(toks), text)
        return result

    leaves = ["_", "x", "变量"]
    trees = leaves + list(it.product(leaves, repeat=2)) + list(it.product(leaves, repeat=3))
    total = 0
    for tree in it.chain(trees, it.product(trees, repeat=2)):
        text = render(tree)
        node, diags = parse(text), ()
        check(node == tree and render(node) == text and not diags, text)
        spaced = text.replace(", ", ",\r\n\t")
        check(parse(spaced) == tree, spaced)
        total += 2
    cases("pattern parse/print and whitespace normalization", total)
    # Extract both traversals directly. WithParens carries tokens, not a child declaration.
    visitor = SRC["syntax/ast_visitor"].split("func visitMacroExpandExpr(")[1].split("\n    }")[0]
    collector = SRC["syntax/ast_rewriter"].split("case macroExpandExpr: MacroExpandExpr =>")[1].split("case macroExpandParam:")[0]
    for block, op, obj in [(visitor, "walk", "node"), (collector, "childNodes.add", "macroExpandExpr")]:
        require = [f"{op}({obj}.calleeMacro)", f"WithoutParens(decl) => {op}(decl)",
                   "WithParens(_) => return"]
        check(all(x in block for x in require) and block.count(op+"(") == 2, block)
    require_source("syntax/macro", "if (lParenPos.isSome())", "return WithParens(",
                   "return WithoutParens(", "CodePositionRange(v, v + size)")
    require_source("syntax/ast_visitor", "for (pattern in node.subPatterns)", "walk(pattern)")
    require_source("syntax/ast_rewriter", "for (pattern in tuplePattern.subPatterns)", "childNodes.add(pattern)")
    require_source("syntax/basic", "this.node = node", "this.diags = diags")
    require_source("syntax/public_parse_apis", "ParsingResult<SyntaxTreeNode>(res, diags)")
    require_source("syntax/code_position", "this.line + right.line, right.column")
    require_source("syntax/syntax_node_impl", "stack.add(nt.children[i])","offset.moveNode(child)")
    require_source("syntax/syntax_tree_node", "startPos + nodeImpl.offset")
    require_source("syntax/pattern", "comma + SyntaxNodeKind.CommaToken.size")
    require_source("syntax/syntax_node_impl_translator", "commasPos.add(startPos + lp.offset)")
    require_source("syntax/parser_impl", "commaPos[i - 1], SyntaxNodeKind.CommaToken")
    require_source("syntax/parser", "Parser(\"\").parseFromText(text)")

    # A same-kind RefExpr replacement followed by unchanged macro input tokens.
    require_source("syntax/ast_rewriter", "let specialRewrited = walkAndRewriteSpecialNode(",
                   "hasRewritedChild = hasRewritedChild || specialRewrited",
                   "case SyntaxNodeKind.TokenList => newNodeImpl.add(impl)",
                   "let rewritedNode = if (hasRewritedChild)")
    creator = SRC["syntax/syntax_node_impl_creator"].split("func createMacroExpandExprImpl(")[1]
    creator = creator.split("case MacroExpandInput.WithoutParens")[0]
    check(creator.index("parts.add(calleeMacro.nodeImpl)") <
          creator.index("case MacroExpandInput.WithParens") <
          creator.rindex("buildNonTerminal(SyntaxNodeKind.TokenList"), "macro child order")
    def rewrite_macro(old, replacement, keep=True):
        changed, trace = False, []
        for child in ("@", "RefExpr", "(", "TokenList", ")"):
            if child == "RefExpr":
                changed = changed or old != replacement
            elif child == "TokenList":
                changed = changed and keep  # helper reports only its own subtree
            trace.append(changed)
        return replacement if changed else old, trace

    returned, trace = rewrite_macro("M", "N")
    check(trace[1] and trace[-1] and returned == "N", "macro rewrite flag is sticky")
    check(rewrite_macro("M", "M")[0] == "M", "unchanged macro is kept")
    check(rewrite_macro("M", "N", keep=False)[0] == "M", "overwritten flag must lose the rewrite")


@model
def pool():
    require_source("net/http/http_client1_1", "current >= poolSize",
                   "connNum.compareAndSwap(current, current + 1)", "idleCount.fetchAdd(1) >= poolSize")
    a, h, t, limit = z.Ints("active plain tls capacity")
    domain = [limit > 0, a >= 0, a <= limit, h >= 0, t >= 0, h+t <= limit]
    bounds = lambda x, y: z.And(0 <= x, x <= limit, 0 <= y, y <= limit)
    prove("reserve at full capacity", domain, bounds(z.If(a < limit, a+1, a), h+t),
          bounds(z.If(a <= limit, a+1, a), h+t))
    prove("return checks both protocols", domain+[a > 0],
          bounds(a-1, z.If(h+t < limit, h+t+1, h+t)),
          bounds(a-1, z.If(h < limit, h+t+1, h+t)))
    prove("checkout idle", domain+[a < limit, t > 0],
          z.And(bounds(a+1, h+t-1), a+1+h+t-1 == a+h+t))
    # Linearized reservations. Independent counters are checked against socket ownership.
    def edges(s):
        slots, active, idle, closed = s
        for j, v in enumerate(slots):
            def change(new, da, di):
                return slots[:j]+(new,)+slots[j+1:], active+da, idle+di, closed
            if v == "free" and active < 2 and not closed:
                yield "reserve", change("pending", 1, 0)
            if v == "pending":
                yield "created", change("busy", 0, 0)
                yield "failed", change("free", -1, 0)
            if v == "idle":
                if active < 2:
                    yield "reuse", change("busy", 1, -1)
                yield "stale", change("free", 0, -1)
            if v == "busy":
                yield "discard", change("free", -1, 0)
                if idle < 2:
                    yield "return", change("idle", -1, 1)
                else:
                    yield "evict", change("free", -1, 0)
        if not closed:
            yield "close", (("free",)*4, 0, 0, True)

    def inv(s):
        slots, a, idle, closed = s
        return (a == slots.count("pending")+slots.count("busy") <= 2
                and idle == slots.count("idle") <= 2 and (not closed or a+idle == 0))

    explore("HTTP/1 active and idle quotas", (("free",)*4, 0, 0, False), edges, inv,
            "reserve created failed reuse stale return discard evict close".split())


@model
def cookies():
    require_source("net/http/cookie","return isTokenString(name)",
                   "0x21 <= byte && byte < 0x7f && byte != 0x22 && byte != 0x2c && byte != 0x3b && byte != 0x5c")
    require_source("net/http/message_utils","return Str(str).isValidToken()")
    require_source("net/http/cookie_jar", 'nameAndValue.split("=", 2)',
                   'hostLower.endsWith("." + domainLower) && !isIPAddress(hostLower)',
                   "requestPath[cookiePath.size] == b'/'", "Int64.Min", "Int64.Max")
    b = z.Int("octet")
    source = z.And(b >= 33, b < 127, *[b != k for k in (34, 44, 59, 92)])
    grammar = z.Or(b == 33, *[z.And(b >= l, b <= h)
                               for l, h in [(35,43), (45,58), (60,91), (93,126)]])
    prove("RFC 6265 cookie-octet without backslash exclusion", [0 <= b, b < 256],
          source == grammar, z.Or(source, b == 92) == grammar)
    digit, prefix, bound = z.Ints("digit prefix bound")
    sat = lambda n: minz(n, bound)
    prove("Max-Age decimal saturation", [prefix >= 0, digit >= 0, digit < 10,
          z.Or(bound == 2**63, bound == 2**63-1)],
          sat(sat(prefix)*10+digit) == sat(prefix*10+digit))
    require_source("net/http/cookie_jar","adjustedYear >= 70 && adjustedYear <= 99",
                   "adjustedYear += 1900", "adjustedYear += 2000")
    year = z.Int("year")
    adjusted = z.If(year >= 70,year+1900,year+2000)
    prove("cookie two-digit year crossover",[0 <= year, year <= 99],
          z.And(adjusted >= 1970,adjusted <= 2069, adjusted%100 == year),
          z.If(year > 70,year+1900,year+2000) <= 2069)
    months = dict(re.findall(r'case "([a-z]{3})" => Some\((\d+)\)',SRC["net/http/cookie_jar"]))
    check([int(months[k]) for k in "jan feb mar apr may jun jul aug sep oct nov dec".split()]
          == list(range(1,13)),months)
    # Reconstruct the token-name character set from the HTTP lookup table cases.
    table = SRC["net/http/str"].split("if (b.isAsciiNumberOrLetter())")[1].split("case _ =>")[0]
    punct = set()
    for choices in re.findall(r"case (.*?) =>\s*flags \|= CHAR_TOKEN", table):
        punct.update(x[-1] for x in re.findall(r"b'(\\?.)'", choices))
    check(punct == set("!#$%&'*+-.^_" + chr(96) + "|~"), punct)

    def parse(header, request):
        pair, *attrs = header.strip().split(";")
        key, sep, val = (v.strip() for v in pair.partition("="))
        if not sep or not key or not all(c in punct or c.isascii() and c.isalnum() for c in key):
            return None
        inner = val[1:-1] if len(val) >= 2 and val[0] == val[-1] == '"' else val
        if any(not 33 <= ord(c) < 127 or c in '",;\\' for c in inner):
            return None
        default = request[:request.rfind("/")] if request.startswith("/") and request.rfind("/") > 0 else "/"
        age, path, secure = None, None, False
        for attr in attrs:
            name, _, value = (v.strip() for v in attr.partition("="))
            name = name.lower()
            if name == "max-age" and re.fullmatch("-?[0-9]+", value):
                age = max(-2**63, min(2**63-1, int(value)))
            if name == "path":  # printable ASCII path fragment
                path = value if value.startswith("/") else default
            if name == "secure":
                secure = True
        return key, val, age, path, secure

    tests = {"a=b=c; SeCuRe; Path=x; Max-Age=4; Max-Age=+2": ("a","b=c",4,"/x",True),
             'a=""; Max-Age=4; Max-Age=-8': ("a",'""',-8,None,False),
             "a=; Max-Age="+"9"*40: ("a","",2**63-1,None,False),
             "a=1; Max-Age=-"+"9"*40: ("a","1",-2**63,None,False),
             "a": None, "=value": None, "a b=4": None, 'a="b c"': None}
    for header, expected in tests.items():
        check(parse(header, "/x/y") == expected, header)
    paths = ["/"+"".join(s) for n in range(5) for s in it.product("/ab", repeat=n)]
    for req, path in it.product(paths, repeat=2):
        matches = req == path or req.startswith(path) and (
            path.endswith("/") or req[len(path)] == "/")
        check(matches == (req == path or req.startswith(path if path.endswith("/") else path+"/")),
              (req, path))
    hosts = ["example.org", "a.example.org", "badexample.org", "127.0.0.1", "0.0.1"]
    for host, domain in it.product(hosts, repeat=2):
        ip = host == "127.0.0.1"
        suffix = host == domain or (not ip and host.endswith("."+domain))
        check(suffix == (host == domain or not ip and
              host.split(".")[-len(domain.split(".")):] == domain.split(".")), (host,domain))
    cases("Set-Cookie, path and domain boundaries", len(tests)+len(paths)**2+len(hosts)**2)


@model
def streams():
    require_source("net/http/http_client2_0", "activeClientStreamNum.fetchAdd(1) >= maxConcurrentStreams",
                   "lastStreamId.fetchAdd(2) + 2", "min(maxStreamId.load(), frame.lastStreamId)",
                   "let removed = streams.remove(id)")
    require_source("net/http/http_server2_0", "id <= lastClientStreamId", "id > MAX_STREAM_ID",
                   "recentClosedIds.record(id)", "head = (head + 1) % capacity")
    last, active, cap, cut, peer = z.Ints("last active cap cut peer")
    new = z.If(last == 0, 1, last+2)
    prove("odd ID progression before exhaustion",
          [last >= 0, last <= 2**31-3, z.Or(last == 0, last%2 == 1)],
          z.And(new > last, new%2 == 1, new <= 2**31-1))
    prove("client admission rollback", [0 <= active, active <= cap],
          z.If(active >= cap, active+1-1, active+1) <= cap,
          z.If(active > cap, active+1-1, active+1) <= cap)
    prove("GOAWAY cut cannot increase", [cut >= 0, peer >= 0],
          z.And(minz(cut,peer) <= cut, minz(cut,peer) <= peer), peer <= cut)

    require_source("net/http/http_client2_0", "lastPPStreamId.store(pushId)",
                   "activePPStreamNum.fetchSub(1)", "activeClientStreamNum.fetchSub(1)",
                   "httpEngine.lastStreamId.load() >= httpEngine.maxStreamId.load()")
    require_source("net/http/constants", "MAX_STREAM_ID: UInt32 = UInt32(2 ** 31 - 1)")

    # All orderings of two select/send pairs, assuming no intervening response or close.
    maximum = 2**31-1
    schedules, violations = [], []
    for steps in it.permutations(("selectA","selectB","sendA","sendB")):
        if any(steps.index("select"+t) > steps.index("send"+t) for t in "AB"):
            continue
        schedules.append(steps)
        cursor, selected = maximum-2, {}
        for op in steps:
            t = op[-1]
            if op.startswith("select"):
                selected[t] = cursor < maximum
            elif selected[t]:  # other sends go to a fresh engine
                cursor += 2
        if cursor > maximum:
            violations.append((steps,cursor))
    check(len(violations) == 4 and len(schedules) == 6, "review concurrent allocation finding")
    print("  FINDING http_client2_0.cj:986  near-exhaustion allocation:", violations[0])

    def client(s):
        last, push, live, count, pp, closing, cut = s
        if not closing and last < 7 and count < 2:
            new = last+2 if last else 1
            yield "send", (new, push, live | {new}, count+1, pp, False, cut)
        if count and push < 4 and not closing:
            if pp >= 1:
                yield "refuse", (last, push+2, live, count, pp, closing, cut)
            else:
                yield "push", (last, push+2, live | {push+2}, count, pp+1, closing, cut)
        for i in [1,2,3,4,5,7]:
            normal = int(i in live and i%2 == 1)
            pushed = int(i in live and i%2 == 0)
            yield "purge" if i in live else "repeat", (
                last, push, live-{i}, count-normal, pp-pushed, closing, cut)
        for i in [0,1,3,5,7]:
            yield "goaway", (last, push, live, count, pp, True, min(cut,i))

    def client_inv(s):
        last, push, live, count, pp, closing, cut = s
        return (sum(i%2 for i in live) == count <= 2 and len(live)-count == pp <= 1
                and all(i <= (last if i%2 else push) for i in live)
                and (closing or cut == 7))

    explore("H2 client request and push tables", (0,0,frozenset(),0,0,False,7), client, client_inv,
            ["send","purge","repeat","goaway","push","refuse"])

    # Ring and membership set use separate representations. The FIFO is a ghost history.
    def record(s, i):
        ring, head, count, ids, history = s
        r = list(ring)
        if count == 2:
            ids = ids - {r[head]}
            r[head] = i
            head = (head+1)%2
        else:
            r[(head+count)%2] = i
            count += 1
        return tuple(r), head, count, ids|{i}, (history+(i,))[-2:]

    def server(s):
        last, push, live, closed, recent = s
        for i in (1,3,5,7):
            if i <= last:
                continue
            if closed:
                yield "ignore", (i,push,live,closed,record(recent,i))
            elif len([k for k in live if k%2]) < 2:
                yield "open", (i,push,live|{i},closed,recent)
            else:  # quiescent outcome after immediate over-limit close
                yield "limit", (i,push,live,closed,record(recent,i))
        if push < 4 and not closed:
            yield "push", (last,push+2,live|{push+2},closed,recent)
        for i in live:
            yield "purge", (last,push,live-{i},closed,record(recent,i) if i%2 else recent)
        yield "closing", (last,push,live,True,recent)

    def server_inv(s):
        last, push, live, closed, (r,h,n,ids,history) = s
        if tuple(r[(h+k)%2] for k in range(n)) != history or set(history) != ids:
            return False
        if ids & live or len(ids) != n or any(i%2 == 0 or i > last for i in ids):
            return False
        for i in range(1,9):
            high = last if i%2 else push
            # live, known closed, historical unknown, or not yet opened
            if sum((i in live, i <= high and i not in live and (i%2 == 0 or i in ids),
                    i <= high and i not in live and i%2 == 1 and i not in ids, i > high)) != 1:
                return False
        return sum(i%2 for i in live) <= 2

    ring = ((0,0),0,0,frozenset(),())
    explore("H2 server table and closed-ID ring", (0,0,frozenset(),False,ring),
            server, server_inv, ["open","ignore","limit","push","purge","closing"])


@model
def redirect():
    src = SRC["net/http/client"]
    require_source("net/http/client", "var reqsCnt = 0", "reqsCnt++", "Redirect loop exceeded 10 times.",
                   'response.headers.getInternal("location").isNone()', 'case 303 => "GET"')
    # The guard is `reqsCnt >= limit`, so the largest admitted count is limit - 1.
    threshold = int(re.search(r"if \(reqsCnt >= (\d+)\)", src)[1])
    check(src.index("reqsCnt >=") < src.index("reqsCnt++") < src.index("= redirectOnce("), "guard order")
    require_source("net/http/utils", "code >= 300 && code < 400 && code != HttpStatusCode.STATUS_NOT_MODIFIED")
    require_source("net/http/http_client2_0", "retryOnDeadConn: false, retryOnClosing: false",
                   "retryOnDeadConn: retryOnDeadConn, retryOnClosing: false")
    hops = z.Int("hops")
    prove("actual redirect bound", [hops >= 0, hops <= threshold],
          z.If(hops >= threshold, hops, hops+1) <= threshold)
    # Model successful single-Location redirects, terminal outcomes and retry tokens.
    def edges(s):
        hops, method, trailers, dead, closing, phase, attempts = s
        if phase == "done":
            return
        def stop(label):
            return label, (hops,method,trailers,False,False,"done",attempts)
        yield stop("no-location")
        yield stop("final")
        yield stop("multiple-locations")
        if phase == "h2":
            yield stop("protocol-negotiation-error")
            yield "fallback", (hops,method,trailers,False,False,"h1",attempts+1)
            if closing:
                yield "closing", (hops,method,trailers,dead,False,phase,attempts+1)
            if dead and method in ("GET","HEAD","PUT"):  # reused, dead, no GOAWAY
                yield "dead", (hops,method,trailers,False,False,phase,attempts+1)
        if hops >= threshold:
            yield stop("limit")
            return
        for status, same in it.product([301,302,303,307,308], [True,False]):
            target = "GET" if status == 303 or status in (301,302) and method != "HEAD" else method
            keep = trailers and same and target != "GET"
            check(not keep or same and target == method, "trailers")
            yield "follow", (hops+1,target,keep,True,True,"h2",1)

    def inv(s):
        hops, method, trailers, dead, closing, phase, attempts = s
        return (hops <= 10 and attempts <= 4 and (method != "GET" or not trailers)
                and (phase != "h2" or attempts+int(dead)+int(closing) <= 3))

    for method in ("HEAD","POST","PUT"):
        explore("redirect/retry "+method,(0,method,True,True,True,"h2",1),edges,inv,
                ["follow","no-location","fallback","closing","dead","limit"])
    state = (0,"PUT",True,True,True,"h2",1)
    trace = [state[0]]
    for _ in range(12):
        choices = dict(edges(state))
        if "limit" in choices:
            break
        state = choices["follow"]
        trace.append(state[0])
    check(trace[-1] == 10, "at most ten redirects are followed")


@model
def codecs():
    require_source("encoding/json/stream/json_reader", "((num1 << 10) | num2) + 0x10000",
                   "!isHighSurrogate(rawNum1) || !isLowSurrogate(rawNum2)")
    hi, lo = z.Ints("high low")
    scalar = 65536 + (hi%1024)*1024 + lo%1024
    inverse = lambda c: z.And(c >= 65536, c <= 0x10ffff, (c-65536)/1024+0xd800 == hi,
                              c%1024+0xdc00 == lo)
    prove("surrogate low bits swapped", [0xd800 <= hi, hi <= 0xdbff, 0xdc00 <= lo, lo <= 0xdfff],
          inverse(scalar), inverse(65536+(lo%1024)*1024+hi%1024))
    require_source("encoding/json/write_buffer", "lengths[127] = 5", "lengths[Int64(b'&')] = 5",
                   "raw.size + extra + 2")
    short = dict(zip(b'\b\t\n\f\r"\\', b'btnfr"\\'))
    for safe, b in it.product((False,True), range(256)):
        extra = 5 if b < 32 or b == 127 or safe and b == 38 else 0
        if b in short:
            extra = 1
            wire = bytes([92,short[b]])
        elif b < 32 or b == 127 or safe and b == 38:
            wire = ("\\u%04x" % b).encode()
        else:
            wire = bytes([b])
        check(len(wire) == extra+1, b)
        if b < 128:
            check(json.loads(b'"'+wire+b'"') == chr(b), wire)
    cases("JSON escape width in both modes", 512)

    require_source("encoding/url/url", "let decodedByte = (h1 << 4) | h2")
    require_source("encoding/url/form", "buf[pos] = b'+'", "capacity = count * 2")
    require_source("encoding/url/url_util", "FORM_SAFE = urlByteTable(UNRESERVED)",
                   "((h1 | h2) & 0xF0u8) != 0")
    x, y = z.BitVecs("hex1 hex2", 8)

    def nibble(c):
        inrange = lambda l,h: z.And(z.UGE(c,l),z.ULE(c,h))
        return z.If(inrange(48,57), c-48, z.If(inrange(65,70), c-55,
                    z.If(inrange(97,102), c-87, z.BitVecVal(255,8))))

    def hex_digit(v):
        return z.If(z.ULT(v,10),v+48,v+55)

    u, v = nibble(x), nibble(y)
    prove("hex validation of second digit", [], (((u|v)&240) == 0) == z.And(u != 255,v != 255),
          ((u&240) == 0) == z.And(u != 255,v != 255))
    a, b = nibble(hex_digit(z.LShR(x,4))), nibble(hex_digit(x&15))
    prove("percent triplet nibble order", [], (a<<4 | b) == x, (b<<4 | a) == x)
    n, length, written = z.Ints("pairs raw written")
    prove("form allocation covers separators", [n > 0, length >= 0, written >= 0, written <= 3*length],
          written+2*n-1 < 3*length+2*n)
    masks = SRC["encoding/url/url_util"]
    specials = re.search(r'SPECIAL_CHAR = strToCharSet\("([^"]+)"', masks)[1].encode()
    digits = re.search(r'HEX_BYTE_ARR = "([^"]+)"', masks)[1].encode()
    for form, c in it.product([True,False],range(256)):
        if bytes([c]).isalnum() or c in (b"-._~" if form else specials):
            encoded = bytes([c])
        elif form and c == 32:
            encoded = b"+"
        else:
            encoded = bytes([37,digits[c>>4],digits[c&15]])
        result = (int(encoded[1:],16) if encoded.startswith(b"%") else
                  32 if form and encoded == b"+" else encoded[0])
        check(result == c and (not form or not set(encoded) & {38,61}), (c, encoded))
    cases("form and component byte round trips",512)


@model
def serialization():
    serial = SRC["serialization/serialization/serializable"]
    val = z.Int("value")
    for width,p in [(16,11),(32,24),(64,53)]:
        bound = int(re.search(rf"FLOAT{width}_MAX_SAFE_INT: Int64 = (\d+)",serial)[1])
        accepted = z.Not(z.Or(val > bound,val < -bound))
        prove(f"Float{width} safe range", [-2**63 <= val,val < 2**63],
              accepted == (z.Abs(val) < 2**p))
    data = "serialization/serialization/data_model"
    require_source(data, "fieldsExposed = true", "fieldIndex = None", "map.addIfAbsent(name, i)",
                   "!fieldsExposed && size > INDEX_THRESHOLD")
    threshold = int(re.search(r"INDEX_THRESHOLD: Int64 = (\d+)",SRC[data])[1])
    # Compare list and lazy first-index paths against ordered replace-or-append.
    total = 0
    for n in (threshold-1,threshold,threshold+1,threshold+2):
        for duplicate, exposed in it.product((False,True),repeat=2):
            fields = [(j,j) for j in range(n)]
            if duplicate:
                fields[-1] = (0,-1)
            index = {}
            for j,(k,_) in enumerate(fields):
                index.setdefault(k,j)
            if exposed:
                fields.reverse()
                index.clear()
            for key in range(n+1):
                pos = next((j for j,(k,_) in enumerate(fields) if k == key), n)
                if not exposed and n > threshold:
                    i = index.get(key,n)
                else:
                    i = 0
                    while i < n and fields[i][0] != key:
                        i += 1
                check(i == pos, "lookup")
                out = fields.copy()
                out[i:i+1] = [(key,42)]
                check(out == fields[:pos]+[(key,42)]+fields[pos+1:], "upsert")
                total += 1
    cases("field index threshold, exposure and duplicate keys",total)
    # Constructor tags from actual conversion branches and ordered array mapping.
    code = SRC["encoding/json/to_json"]
    forward = dict(re.findall(r"case \w+: Json(\w+) => DataModel(\w+)\(",code))
    backward = dict(re.findall(r"case \w+: DataModel(\w+) => return Json(\w+)\(",code))
    check(set(forward) == {"Int","String","Bool","Float","Null"},forward)
    for k,v in forward.items():
        check(backward[v] == k, k)
    require_source("encoding/json/to_json", "list.add(fromJson(ji[i]))","jv.add(ji[i].toJson())")
    require_source("unittest/data/json_strategy", "case arr: JsonArray", "data.getItems() |> map",
                   "T.deserialize(it)")
    require_source("unittest/data/csv_strategy", "currentColumnIdx >= UInt64(header.size)",
                   "rowFinished && currentRowData.size != header.size")
    # Distinct headers, no skipped columns. A duplicate key reduces map cardinality.
    supplied, headers, distinct = z.Ints("columns headers unique")
    prove("CSV row width and distinct keys", [supplied >= 0,headers > 0,distinct >= 0,distinct <= supplied],
          z.Implies(z.And(supplied <= headers,distinct == headers),supplied == headers),
          z.Implies(supplied <= headers,supplied == headers))
    for count in range(6):
        for row in it.product(forward, repeat=count):
            seq = [(forward[k],j) for j,k in enumerate(row)]
            check([(backward[k],j) for k,j in seq] == list(zip(row,range(count))), row)
    cases("JSON scalar-tag sequences to length five",sum(len(forward)**k for k in range(6)))


@model
def intern():
    require_source("string_intern/cache","func putObjectIfAbsent(key: K, value: V): ?V")
    require_source("string_intern/i_cache","func putIfAbsent(cobj: ICacheObj<K, V>): ?ICacheObj<K, V>")
    require_source("string_intern/i_cache_config","this._maxObjects = maxObjects",
                   "this._spoolChunkSize = spoolChunkSize","this._evictionType = evictionType")
    require_source("string_intern/i_link_list","func popLast(): Option<T>",
                   "func prepend(element: T)", "func makeFirst(element: T): Bool")
    require_source("string_intern/concurrent_skiping_link_list","valueList.removeLast()",
                   "valueMap.remove(key)", "valueList.addFirst(element)")
    require_source("string_intern/base_memory_cache","var cobjOp = get(key)",
                   "if (cobjOp.isSome())", "return cobjOp", "put(cobj)")
    policies = set(re.findall(r"^\s*\| (\w+)",SRC["string_intern/cache_eviction_type"],re.M))
    routed = set(re.findall(r"CacheEvictionType\.(\w+)",SRC["string_intern/cache_proxy"]))
    check(routed <= policies and policies-routed == {"Empty","WTinyLFU"},policies)
    require_source("string_intern/intern_string_pool", "CacheEvictionType.LRU","spoolChunkSize: 1",
                   "_cache.putObjectIfAbsent(value, value)", "case Some(existing) => return existing")
    require_source("string_intern/cache_proxy", "case CacheEvictionType.FIFO => cache = FIFOMemoryCache",
                   "case CacheEvictionType.LRU | CacheEvictionType.DEFAULT => cache = LRUMemoryCache")
    require_source("string_intern/base_double_linked_list_memory_cache",
                   "min(size - 1, max(overflow, min(size, configuredChunk)))")
    require_source("string_intern/i_cache_obj_attr", "_policyWeight: Int64 = 0", "_queueType = WINDOW")
    require_source("string_intern/i_cache_obj", "this._key = key", "this._value = value")
    require_source("string_intern/lru_memory_cache","makeFirst(cacheObj.key)")
    check(re.search(r"func adjustCacheAfterHit[^{]+\{\s*\}",SRC["string_intern/fifo_memory_cache"]),
          "FIFO hit order")
    n, cap, chunk = z.Ints("size capacity chunk")
    drop = minz(n-1,maxz(n-cap,minz(n,z.If(chunk>0,chunk,1))))
    prove("spool must retain newest", [cap > 0, n > cap],
          z.And(n-drop >= 1,n-drop <= cap), n-minz(n,maxz(n-cap,chunk)) >= 1)
    # Key -> identity. Two distinct identities can have equal text.
    old, one, two = z.Ints("old first second")
    first = z.If(old == -1,one,old)
    second = z.If(first == -1,two,first)
    prove("racing putIfAbsent returns resident", [old >= -1,one >= 0,two >= 0],
          z.And(first == second, z.Implies(old != -1, second == old)), first == two)

    for lru in [False,True]:
        # Reference order is oldest first. The implementation prepends, then pops last.
        def edges(s):
            queue, entries, order = s
            yield "clear", ((),(),())
            for k in range(3):
                for op in ("put","hit","ifAbsent","remove"):
                    keys, objs, ref = list(queue),dict(entries),list(order)
                    if op == "remove":
                        if k in objs:
                            keys.remove(k)
                            ref.remove(k)
                            del objs[k]
                    elif op == "put" or op == "ifAbsent" and k not in objs:
                        if k in objs:
                            keys.remove(k)
                            ref.remove(k)
                        objs[k] = (k,0,"WINDOW")
                        keys.insert(0,k)
                        ref.append(k)
                        if len(keys) > 2:
                            del objs[keys.pop()]
                            ref.pop(0)
                    elif k in objs and lru:
                        keys.insert(0,keys.pop(keys.index(k)))
                        ref.append(ref.pop(ref.index(k)))
                    yield op, (tuple(keys),tuple(sorted(objs.items())),tuple(ref))

        def inv(s):
            q, entries, ref = s
            return (q == ref[::-1] and len(q) == len(entries) <= 2 and set(q) == set(dict(entries))
                    and all(k == o[0] for k,o in entries))

        explore("LRU" if lru else "FIFO",((),(),()),edges,inv,["clear","put","hit","ifAbsent","remove"])


@model
def fuzz():
    require_source("fuzz/fz_exception",'return "ExhaustedException"')
    require_source("fuzz/native","func memcpy(", "count: UIntNative","func _exit(status: Int32)",
                   "func exit(status: Int32)", "func CJ_CORE_ErrorPrintUTF8(")
    require_source("fuzz/oom_handler","LibC.mallocCString(oomInformation)")
    require_source("fuzz/report","extend Exception <: IReportable","extend Error <: IReportable",
                   "e.report()", "this.printStackTrace()")
    require_source("fuzz/data_provider", "count > remainingBytes / elemSize", "this.offset += count",
                   "this.remainingBytes -= count")
    require_source("fuzz/callback", "memcpy(ptr.pointer, data, size)", "releaseArrayRawData(ptr)",
                   "catch (e: ExhaustedException)", "fuzzer.dpMaxLen <= UInt32(size)",
                   "CJ_CORE_ErrorPrintUTF8(oomString.getChars(), oomString.size(), true, true)")
    size, offset, count = z.Ints("size offset count")
    remaining = size-offset
    for width in (1,2,4,8):
        consumed = count*width
        prove(f"consume {width}-byte elements", [0 <= offset,offset <= size,size < 2**63,
              count >= 0,count <= remaining/width],
              z.And(offset+consumed <= size,remaining-consumed >= 0,
                    offset+consumed+(remaining-consumed) == size),
              offset+consumed+remaining == size if width == 8 else None)
    # Ordered catch clauses inside the callback. Model normal FFI return and terminal exits.
    def edges(s):
        phase, pinned, released, reports, prints = s
        if phase == "start":
            yield "pin", ("copy",True,0,0,0)
        if phase == "copy":
            for action in ("memcpy","skip"):
                yield action, ("target",False,1,0,0)
        if phase == "target":
            yield "ok", ("return",False,released,0,0)
            for n in (0,3,4,5):
                if n >= 4:
                    yield "exhausted", ("_exit",False,released,0,0)
                else:
                    yield "short", ("reject",False,released,0,0)
            for kind in ("Exception","Error","OOM"):
                oom = kind == "OOM"
                yield kind, ("exit",False,released,int(not oom),int(oom))

    def inv(state):
        phase, pinned, released, reports, prints = state
        return (pinned == (phase == "copy") and released == int(phase not in ("start","copy"))
                and reports+prints == int(phase == "exit"))

    explore("provider callback",("start",False,0,0,0),edges,inv,
            ["short","exhausted","OOM","Error","Exception","memcpy","skip","ok"])


def top_params(text):
    if not text.startswith("("):
        return None
    level = 0
    for j,ch in enumerate(text):
        level += (ch == "(") - (ch == ")")
        if not level:
            return text[:j+1] if text[j+1:].lstrip(" ").startswith("->") else None
    return None


@model
def aspects():
    collect = "aspect_cj/plugins/collect_aspects/collect_aspects"
    weave = "aspect_cj/plugins/weave_aspects/weave_aspects"
    require_source(collect, "hasInsertAnno && hasReplaceBodyAnno", "params.splitAt(params.size - 1)",
                   "aspectParams.splitAt(1)", "if (depth == 0)")
    require_source(weave, "expectedParamsNum -= 1", "args.add(f)", "wrapperFunc.appendAttributesFrom(f)",
                   "f.setPrivate()", "InsertPosition.Before(e)", "return IRActionMode.Skip")
    require_source("aspect_cj/aspect_cj","item == INSERT_AT_ENTRY_ANNO_CLASS_NAME || item == INSERT_AT_EXIT_ANNO_CLASS_NAME",
                   "item == REPLACE_FUNC_BODY_ANNO_CLASS_NAME")
    # Counts include any receiver. Replacement metadata includes the original function.
    argc, target = z.Ints("argc target")
    replace, member, instance = z.Bools("replace receiver_only_aspect instance_target")
    forwarded = argc-z.If(replace,1,0)
    receiver = z.And(z.Not(replace),member,forwarded == 1)
    ok = z.If(receiver,z.And(instance,target >= 1),z.Or(forwarded == 0,forwarded == target))
    arity = z.If(receiver,1,z.If(forwarded == 0,0,target))
    prove("replacement missing original argument",
          [argc >= 0,target >= 0,z.Implies(replace,argc >= 1),ok],
          z.And(arity+z.If(replace,1,0) == argc,arity <= target),arity == argc)

    require_source("plugin/register","subClassDecl.isGenericDecl", 'superName == "CHIRPluginBase"',
                   "PluginManager.registerCHIRPlugin")
    require_source("plugin/manager/manager", "_chirPlugins.add(f)")
    require_source("plugin/manager/base","this._name = name","func run(pkg: Package): Bool")
    require_source("plugin/manager/execute","success = plugin.run(pkg) && success",
                   "success &&= false","PluginResult(CPointer<UInt8>(), 0, false)")
    # Each valid expansion registers one factory. Failure is sticky but later runs still happen.
    def plugin_edges(s):
        i, successful, failures = s
        if i < 4:
            for action in ("true","false","throw"):
                ok = action == "true"
                yield action,(i+1,ok and successful,failures+int(not ok))
    explore("plugin result fold",(0,True,0),plugin_edges,
            lambda s: 0 <= s[2] <= s[0] and s[1] == (s[2] == 0),["true","false","throw"])
    total = 0
    for seq in it.product(("entry","exit","replace","other"),repeat=4):
        ins = repl = False
        for item in seq:
            ins |= item in ("entry","exit")
            repl |= item == "replace"
            if ins and repl:
                break
        check((ins and repl) == ("replace" in seq and bool({"entry","exit"} & set(seq))), seq)
        total += 1
    cases("mixed aspect collection",total)

    # Parse actual visibility setter writes and bit assignments.
    attrs = SRC["chir/attribute"]
    bits = {k:1<<int(v) for k,v in re.findall(r"case (\w+)\s+=> (\d+)",attrs) if k != "AttrBegin"}
    check(len(set(bits.values())) == len(bits) == 44 and max(bits.values()) < 2**64, bits)
    vis = ["Private","Public","Internal","Protected"]
    mask = sum(bits[k] for k in vis)
    word = z.BitVec("attributes",64)
    for k in vis:
        block = attrs.split(f"func set{k}()")[1].split("}")[0]
        out = word
        for key, enable in re.findall(r"setAttr\(Attribute\.(\w+), (true|false)\)",block):
            out = out|bits[key] if enable == "true" else out & ~bits[key]
        prove("visibility "+k,[],z.And(out & mask == bits[k],out & ~mask == word & ~mask))
    plugin = bits["PluginAdded"]
    require_source("chir/package","GLOBAL_SYMBOL_PREFIX + identifier","setAttr(Attribute.PluginAdded, true)")
    require_source("chir/value","_attributes._attributesInfo |= src._attributes._attributesInfo",
                   "if (user._operands.contains(this))")
    prove("wrapper loses PluginAdded on replace",[],(word|plugin)&plugin != 0,word&plugin != 0)
    prefixes = dict(re.findall(r'const (\w+_PREFIX) = "(.)"', SRC["chir/string_const"]))
    check(len(set(prefixes.values())) == len(prefixes) == 3,prefixes)
    require_source("chir/utils","if (v._identifier.isEmpty())", "LOCAL_VAR_PREFIX + v.topLevelFunc.generateLocalId()")
    for name, prefix in prefixes.items():
        require_source("chir/value",f"removePrefix({name})")
        for raw in ("x","42","@x","%42"):
            check((prefix+raw).removeprefix(prefix) == raw,raw)

    # Expression user lists have set semantics even with repeated operands.
    require_source("chir/expression","_operands[i] = other","other.addUser(this)","operand.removeUser(this)")
    require_source("chir/chir_builder","_parent.insertExpr(expr, _insertPoint)", "_insertPoint++")
    total = 0
    for ops in it.product(range(3),repeat=4):
        for old,new in it.permutations(range(3),2):
            users, operands = set(ops),list(ops)
            for j,key in enumerate(operands):
                if key == old:
                    operands[j] = new
                    users.add(new)
                    if old not in operands:
                        users.discard(old)
                    check(users == set(operands), (ops,j))
            check(old not in users,ops)
            total += 1
    cases("replaceOperand and reverse users", total)
    i, n = z.Ints("insert length")
    prove("insert before exit advances cursor", [0 <= i,i < n], z.And(i+1 < n+1, i < i+1))
    require_source("chir/type_visitor","if (isStop)", "case SKIP => return", "isStop = true")
    require_source("chir/ir_visitor","isStop = (actionResult == IRActionMode.Stop)",
                   "if (actionResult == IRActionMode.Skip)")
    # 0 has children 1 and 3, 1 has child 2, 4 is a second root.
    children = ((1,3),(2,),(),(),())
    for modes in it.product(("continue","skip","stop"),repeat=5):
        seen, stack = [],[4,0]
        while stack:
            node = stack.pop()
            seen.append(node)
            if modes[node] == "stop":
                break
            if modes[node] == "continue":
                stack.extend(reversed(children[node]))
        expected = []
        for j, ancestors in enumerate([(),(0,),(0,1),(0,),()]):
            if any(modes[k] == "skip" for k in ancestors):
                continue
            expected.append(j)
            if modes[j] == "stop":
                break
        check(expected == seen, modes)
    cases("IR/type visitor skip and stop",3**5)


@model
def chir():
    # Read explicit encoder and decoder case arms independently. Exclude throw/default arms.
    enc, dec = [SRC["chir/"+k].replace(chr(96),"") for k in ("serialize","deserialize")]
    for kind,count in [("AccessLevel",3),("TypeKind",31),("ExprKind",80),
                       ("FuncKind",16),("IntrinsicKind",362),("Mode",3)]:
        fwd = re.findall(r"case "+kind+r"\.(\w+)\s*=>\s*(CHIRFormat_\w+\.\w+)",enc)
        back = re.findall(r"case (CHIRFormat_\w+\.\w+)\s*=>\s*"+kind+r"\.(\w+)",dec)
        check(len(fwd) == len(back) == len(dict(fwd)) == len(dict(back)) == count, kind)
        check(dict(back) == {v:k for k,v in fwd},kind)
        if kind in ("Mode","TypeKind"):
            enum = SRC["chir/type"].split("enum "+kind+" {")[1].split("}")[0]
            declared = set(re.findall(r"^\s*\| (\w+)", enum.replace(chr(96),""), re.M))
            check(declared == set(dict(fwd)),(kind,declared ^ set(dict(fwd))))
        cases(kind+" wire inverses",count)

    require_source("chir/debug_location","line > 0 && column > 0",
                   "start.isValid() && end.isValid() && !filePath.isEmpty()")
    require_source("chir/serialize","UInt32(loc.start.line)", "UInt32(loc.end.column)",
                   "Int32(loc._scopeInfo[i])", "fbBuilder.createString(anno._argValues[i])")
    require_source("chir/deserialize","Int64(v)", "argValues[i].getOrThrow()")
    require_source("chir/annotation","_argValues = ArrayList<String>.of(v)")
    coord = z.BitVec("coordinate",64)
    narrowed = z.Extract(31,0,coord)
    prove("position UInt32 wire width",[coord > 0,coord < 2**32],
          z.ZeroExt(32,narrowed) == coord,z.SignExt(32,narrowed) == coord)
    prove("signed scope index",[coord >= -(2**31),coord < 2**31],z.SignExt(32,narrowed) == coord)
    require_source("chir/base","return T.defaultValue()", "v.set(value)", "_chirAnno.add(T.create(value))")
    require_source("chir/chir_anno","func defaultValue(): ?UInt64 { return None }")
    annotations = z.Array("annotations",z.IntSort(),z.IntSort())
    i,j,v = z.Ints("anno_type other value")
    updated = z.Store(annotations,i,v)
    prove("MatchCaseId zero differs from absent",[v >= 0,i != j],
          z.And(updated[i] != -1, updated[i] == v,updated[j] == annotations[j]),
          z.If(v == 0,-1,updated[i]) == v)
    # Check CustomDefKind dispatch from each constructor and its corresponding predicate.
    custom = SRC["chir/custom_type_def"]
    for file,tag in [("class","ClassLike"),("struct","Struct"),("enum","Enum"),("extend","Extend")]:
        require_source("chir/"+file+"_def","super(CustomDefKind."+tag+",")
        check("return _kind == CustomDefKind."+tag in custom.split(f"func is{tag}()")[1].split("}")[0],tag)
    require_source("chir/custom_type_def","return !(this as ClassLikeDef).getOrThrow()._isClass",
                   "return (this as ClassLikeDef).getOrThrow()._isClass")
    tag = z.Int("kind")
    cls = z.Bool("is_class")
    choices = [z.And(tag==0,cls), z.And(tag==0,z.Not(cls)),tag==1,tag==2,tag==3]
    prove("class/interface definition partition",[tag >= 0, tag < 4],
          z.Sum([z.If(t,1,0) for t in choices]) == 1)
    require_source("chir/enum_def","return !_nonExhaustive")
    require_source("chir/to_string_macro/macro","enumDecl.ellipsis.kind == TokenKind.ELLIPSIS",
                   "case _ => throw CHIRException", "superName == \"ToString\"")
    require_source("chir/chir_exception",'return "CHIRException"')
    # Generated constructor spellings preserve identifiers modulo quoting.
    for names in it.permutations(["One","Two",chr(96)+"class"+chr(96)]):
        for ellipsis,manual in it.product((True,False),repeat=2):
            emitted = [] if manual else [n.strip(chr(96)) for n in names]+(["_"] if ellipsis else [])
            check(len(set(emitted)) == (0 if manual else len(names)+int(ellipsis)),names)

    require_source("chir/to_string_utils","if (types.isEmpty())", 'delimiter: ", "')
    require_source("chir/aux_data_structure",'typeVecToString("", _type.paramTypes, "")',
                   'result.append(") -> ")')
    # FuncSigInfo and aspect signature parsing share the parenthesized type syntax.
    total = 0
    for n in range(5):
        for args in it.product(("T","(T, U)","(T) -> U"), repeat=n):
            proto = "("+", ".join(args)+")"
            check(top_params(proto+" -> V") == proto, args)
            check(top_params(proto+" V") is None, args)
            total += 2
    cases("nested function parameter lists",total)


@model
def contracts():
    def source(file, *parts):
        require_source("contract/macros/"+file,*parts)

    source("tokens/tokens", "token.value.size.toString()", 'builder.append(":")',
           'builder.append("|")', "before != LPAREN && before != COMMA")
    source("inheritance/expand","previousSignificantKind(tokens, index) != DOT",
           "!followedByColon(tokens, index)", "arguments[parameterIndex].toTokens()")
    source("inheritance/resolve","invariantLabelIndex(tokens, old)", "replaceIdentifier(tokens, index, newName)")
    source("generate/auxiliary", "span[0] <= index && index < span[1]", "shadowed.add(span[2])")
    source("validation/static_read_context","this.skipNames = skipNames", "this.instanceMembers = instanceMembers")
    source("validation/type", "!context.skipNames.contains(token.value)", "reported.add(token.value)",
           'other == "_abs_" + name || name == "_abs_" + other')
    source("validation/property","case PropKind.Getter => getterNames","case PropKind.Setter => setterNames",
           'hasSetter && !hasModifier(owner.modifiers, "mut")')
    source("validation/function","names.contains(label.name)", "names.add(label.name)")
    source("generate/interface","resolved.conformingMemberSignatures.contains(key)",
           "reportConformingRequires(raw, key", "if (!attrOriginHasOwner(")
    source("generate/type","if (let FunctionClause.Requires(c) <- clause)")
    source("contract_macro","case FunctionClause.Inherit(_) => ()", "names.add(parameter.identifier.value)")
    # Stable key is length-delimited in UTF-8 bytes. Check with an independent decoder.
    seen = set()
    for n in range(5):
        for tokens in it.product(["",":","|","a","a|","1:a","名"],repeat=n):
            raw = [t.encode() for t in tokens]
            key = b"".join(str(len(b)).encode()+b":"+b+b"|" for b in raw)
            tail, out = key,[]
            while tail:
                num, rest = tail.split(b":",1)
                length = int(num)
                out.append(rest[:length])
                check(rest[length] == 124,key)
                tail = rest[length+1:]
            check(out == raw and key not in seen, tokens)
            seen.add(key)
    cases("stable token key decoding and uniqueness",len(seen))
    begin, end, i = z.Ints("start end index")
    inherited = z.Bool("inherited")
    shadow = z.Or(inherited,z.And(begin <= i,i < end))
    prove("shadow ends at exclusive boundary",[begin >= 0,end > begin,i >= 0],
          z.Not(shadow) == z.And(z.Not(inherited),z.Or(i < begin,i >= end)),
          shadow == z.Or(inherited,z.And(begin <= i,i <= end)))
    skip, local, dot, label, call, member, aux, reported = z.Bools(
        "skip local dotted label call member aux reported")
    eligible = z.Not(z.Or(skip,local,dot,reported))
    variable_error = z.And(eligible,aux,z.Not(z.Or(call,label)))
    member_error = z.And(eligible,member,z.Not(label),z.Not(variable_error))
    prove("static reads exempt local bindings",[],
          z.Or(variable_error,member_error) == z.And(eligible,z.Not(label),z.Or(member,z.And(aux,z.Not(call)))))
    # Formal T occurs as a type, a member, a label, and the argument of that label.
    def substitute(tokens):
        out = []
        for j,t in enumerate(tokens):
            before = next((k for k in reversed(tokens[:j]) if k != "\n"),None)
            after = next((k for k in tokens[j+1:] if k != "\n"),None)
            out.append("U" if t == "T" and before != "." and after != ":" else t)
        return out
    for left,right in it.product([[],["\n"],["\n","\n"]],repeat=2):
        seq = ["T","."]+left+["T","(","T"]+right+[":","T",")"]
        check([k for k in substitute(seq) if k != "\n"] == ["U",".","T","(","T",":","U",")"],seq)
    # Only the first occurrence can be a colon-bound label. Later uses stay unchanged.
    def rename(tokens, old, new):
        out = list(tokens)
        ix = [j for j,t in enumerate(tokens) if t != "\n"]
        text = [tokens[j] for j in ix]
        if text[:4] == ["invariant","[",old,"]"]:
            out[ix[2]] = new
        elif old in text:
            j = text.index(old)
            if text[j+1:j+2] == [":"]:
                out[ix[j]] = new
        return out
    for gap in ([],["\n"]):
        for prefix,suffix in [(["invariant","["],["]"]),([], [":"])]:
            condition = gap+suffix+["p","(","p",":","x",")"]
            check(rename(prefix+["p"]+condition,"p","q") == prefix+["q"]+condition,condition)
    call = ["p","(","p",":","x",")"]
    check(rename(call,"p","q") == call,call)
    names = ["x","y","_abs_x","_abs__abs_x"]
    for a,b in it.permutations(names,2):
        clash = a == "_abs_"+b or b == "_abs_"+a
        check(clash == bool({a,"_abs_"+a} & {b,"_abs_"+b}), (a,b))

    # Repeated explicit names collide only within the same accessor and clause kind.
    def edges(s):
        names, errors = s
        for accessor,kind in it.product(("get","set"),("requires","ensures","throws","variable")):
            key = accessor,kind
            yield "duplicate" if key in names else "add", (
                names|{key},errors|{key} if key in names else errors)
    explore("contract name spaces",(frozenset(),frozenset()),edges,
            lambda s: s[1] <= s[0] and len(s[0]) <= 8,["duplicate","add"])
    for clauses in it.product(["inherit","requires","ensures"], repeat=4):
        local_clauses = [k for k in clauses if k != "inherit"]
        check(bool(local_clauses) == (clauses.count("inherit") < len(clauses)),clauses)
        for conforming in (True,False):
            diagnostics = [k for k in local_clauses if conforming and k == "requires"]
            check(len(diagnostics) == conforming*clauses.count("requires"),clauses)
    cases("conforming precondition diagnostics",2*3**4)


def main():
    verify_sources()
    for name, fn in MODELS.items():
        print(f"[{name}]")
        SRC.used.clear()
        fn()
        missing = {k for k,v in SRC.assigned.items() if v == name} - SRC.used
        check(not missing, f"{name} unused anchors: {missing}")
    check(COUNTS["rejected"] >= 8, "too few negative controls")
    print(f"PASS | Z3 {z.get_version_string()} | "
          f"{COUNTS['SMT']} proved, {COUNTS['rejected']} controls rejected, "
          f"{COUNTS['machines']} machines, {COUNTS['states']} states, "
          f"{COUNTS['edges']} transitions, {COUNTS['cases']} enumerated cases")


if __name__ == "__main__":
    main()
