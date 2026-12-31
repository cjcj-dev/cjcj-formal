"""Executable fragments of Layout, Renderer, DiagnosticControls and Report."""
from functools import lru_cache
from itertools import product
import re


def comment(text, nl="\n", indent="", key=False):
    if text.startswith("//"):
        return text.rstrip()
    if "/*" in text[2:-2]:
        return text
    opener = "/**" if text.startswith("/**") and len(text) > 4 else "/*"
    body = text[len(opener):-2]
    rows = body.replace("\r\n", "\n").split("\n")
    lines = [r.strip() if i == 0 else r.strip().removeprefix("*").lstrip()
             for i, r in enumerate(rows)]
    if key:
        return opener + "\n".join(lines).strip()
    if not body.strip():
        return text if text == "/**/" else opener + " */"
    if len(lines) == 1:
        return opener + " " + lines[0] + " */"
    if not lines[-1]:
        lines.pop()
    output = [opener] + [" *"] * (len(lines)-1)
    output = [p + (" " + s if s else "") for p, s in zip(output, lines)]
    return (nl + indent).join(output + [" */"])


# One AST block with a receiver and two method calls. The literal language
# allows ASCII expression atoms, +, = and a non-nested interpolation.
BLOCK = re.compile(r'\s*\{\s*(?P<recv>"""[\s\S]*?"""|"[^"]*"|obj)'
                   r'(?P<gap>\s*)(?P<note>//[^\n\r]*(?=[\n\r])|/\*[\s\S]*?\*/)?'
                   r'\s*(?P<a>\.a\(\))\s*(?P<b>\.b\(\))\s*\}\s*')
INTERP = re.compile(r'\$\{([^{}]*)\}')


def literal(value, nl, step, key=False):
    def rewrite(m):
        rows = [r.strip() for r in m[1].splitlines() if r.strip()]
        parts = [re.findall(r'\w+|[+=]', row) for row in rows]
        if key:
            return "${" + "".join(f"{len(t.encode())}:{t}" for row in parts for t in row) + "}"
        strings = [" ".join(row) for row in parts]
        if value.startswith('"""') and len(rows) > 1:
            # Doc 9 starts from the indentation of the current literal row.
            prefix = value[:m.start()].split("\n")[-1]
            base = " " * (len(prefix) - len(prefix.lstrip())) if "\n" in value[:m.start()] else step
            sep = nl + base + step
            return "${" + sep + sep.join(strings) + nl + base + "}"
        return "${" + " ".join(strings) + "}"
    return INTERP.sub(rewrite, value)


def keys(text):
    m = BLOCK.fullmatch(text)
    if not m:
        return None
    note = m["note"]
    return ("{", literal(m["recv"], "", "", True),
            comment(note, key=True) if note else "", m["a"], m["b"], "}")


def render(text, options, fault=""):
    step, nl, width, mode = options
    m = BLOCK.fullmatch(text)
    receiver = literal(m["recv"], nl, step)
    note = m["note"]
    if note:
        n = min(2, m["gap"].count("\n"))
        receiver += (nl*n + step if n else " ") + comment(note, nl, step)
    col = len((step + receiver).split("\n")[-1])
    expand = (mode == "force" or (mode == "auto" and col + len(m["a"]+m["b"]) > width)
              or (note and note.startswith("//") and fault != "flatten"))
    sep = nl + step*2 if expand else ""
    last = "" if fault == "drop" else m["b"]
    return "{" + nl + step + receiver + sep + m["a"] + sep + last + nl + "}" + nl


def format_checks(s):
    receivers = ('obj', '"${x+y}"', '"""\n // literal  \n  ${x+y}\n"""',
                 '"""\n  ${let x=1\nx+y}\n"""')
    notes = ("", "/*ok*/", "/*a\n*b*/", "// end  \n")
    opts = list(product(("", "  ", "    "), ("\n", "\r\n"), (11, 13, 40), ("force", "auto", "flat")))
    seeds = [(o, 0, src, src) for o, r, c, g in product(opts, receivers, notes, (" ", "\n"*3))
             for src in ["{ " + r + g + c + " .a() .b() }"]]

    def step(state):
        options, i, original, current = state
        if i < 2:
            yield options, i+1, original, render(current, options)

    def safe(state):
        options, i, original, current = state
        if keys(current) is None or keys(current) != keys(original):
            return False
        if i and not current.endswith(options[1]+"}"+options[1]):
            return False
        if i == 2 and current != render(original, options):
            return False
        if i and BLOCK.fullmatch(original)["note"] == "// end  ":
            return "// end" + options[1] + options[0]*2 + ".a()" in current
        return True

    s.bfs("AST block, interpolation, comment and member chain", seeds, step, safe)
    o = ("  ", "\n", 50, "flat")
    src = "{obj // x\n.a().b()}"
    for fault in ("flatten", "drop"):
        s.negative("chain "+fault, keys(src), keys(render(src, o)), keys(render(src, o, fault)))
    s.require(literal(receivers[-1], "\n", "  ") == '"""\n  ${\n    let x = 1\n    x + y\n  }\n"""',
              "interpolation indentation")
    s.require(render("{obj.a().b()}", ("  ", "\n", 13, "auto")) == "{\n  obj.a().b()\n}\n",
              "exact fit")
    s.require(render("{obj.a().b()}", ("  ", "\n", 12, "auto")) == "{\n  obj\n    .a()\n    .b()\n}\n",
              "one column overflow")

    delayed = set()
    for count in (1, 2, 3):
        for rows in product(("", " ", "*", "* x", "x", "**"), repeat=count):
            for opener, nl in product(("/*", "/**"), ("\n", "\r\n")):
                src = opener + "\r\n".join(rows) + "*/"
                first = comment(src, nl)
                second = comment(first, nl)
                s.require(comment(src, key=True) == comment(first, key=True) == comment(second, key=True),
                          ("comment key", src))
                s.require(comment(second, nl) == second, ("third pass", src))
                if first != second:
                    delayed.add((src, first, second))
    s.require(('/*\r\n**/', '/*\n */', '/* */') in delayed, "missing comment witness")
    s.find("cjfmt/src/Layout.cj", "i == lines.size - 1 && line.isEmpty()",
           f"star-only last row delays convergence in {len(delayed)} cases, e.g. "
           + " -> ".join(map(repr, min(delayed, key=lambda x: (len(x[0]),len(x[1]))))))
    # Non-forced, unpaired parentheses wrap the inner sequence in soft
    # breaks. A short final // comment has no right neighbor inside it.
    group = ("(", "x", " ", "// c", ")")
    flat = "".join(group) if sum(map(len, group)) <= 40 else "\n".join(group)
    s.require(")" not in flat.split("//")[0], "flat call witness")
    s.find("cjfmt/src/Layout.cj", "body), options.indentWidth)); parts.add(if (forcedList)",
           r"flat f(x // c\n) hides ) in the comment, so the parse guard must restore the input")
    # sameProgram compares projections separately. This is a guard limitation,
    # not evidence that sequence actually moves comments.
    def project(items):
        return tuple(tuple(x for x in items if x.startswith("/") == c) for c in (False, True))
    s.require(project(["x", "/*a*/", "y"]) == project(["/*a*/", "x", "y"]), "projections")
    s.find("cjfmt/src/Frontend.cj", "commentsBefore.add", "sameProgram alone misses moving /*a*/ across x with unchanged AST")


A, B = "G.DCL.02", "G.CHK.01"


def directive(text, known):
    # The caller passes lexer comments, never string literals.
    start = text.find("cjlint-ignore")
    if start < 0:
        return None
    words = text[start:].split("\n")[0].replace("\t", " ").split(" ")
    if words[0] != "cjlint-ignore":
        return None
    flags = {w[1:].replace("*/", "") for w in words if w.startswith("!")}
    return ("-start" in words, "-end" in words, flags & known)


def suppress(events, fifo=False, inclusive=False):
    stack, hidden = [], set()
    for i, event in enumerate(events, 1):
        if not event:
            continue
        begin, end, rules = event
        if begin:
            stack.append((i, rules))
        elif end and stack:
            first, rules = stack.pop(0 if fifo else -1)
            hidden.update(product(range(first, i+int(inclusive)), rules))
        else:
            hidden.update(product([i], rules))
    return hidden


def expected_mask(events):
    result = set()
    for i, event in enumerate(events, 1):
        if not event:
            continue
        begin, end, rules = event
        if not begin and not end:
            result.update(product([i], rules))
        if begin:
            level = 1
            for j, other in enumerate(events[i:], i+1):
                if other:
                    level += 1 if other[0] else -int(other[1])
                if level == 0:
                    result.update(product(range(i, j), rules))
                    break
    return result


@lru_cache(None)
def glob(pattern, text):
    if not pattern:
        return not text
    if pattern.startswith(b"*"):
        recursive = pattern.startswith(b"**")
        tail = pattern[2 if recursive else 1:]
        if recursive and tail.startswith(b"/") and glob(tail[1:], text):
            return True
        for i in range(len(text)+1):
            if glob(tail, text[i:]):
                return True
            if not recursive and text[i:i+1] == b"/":
                break
        return False
    return bool(text) and (text[0] == pattern[0] or pattern[0] == 63 and text[0] != 47) and glob(pattern[1:], text[1:])


@lru_cache(None)
def match(rule, path):
    raw = rule.strip()
    include = raw.startswith("!")
    raw = raw.removeprefix("!").strip()
    if ".." in raw:
        raise ValueError(rule)
    raw = raw.replace("\\", "/").replace("/./", "/").replace("//", "/")
    if raw.startswith("./"):
        raw = raw[1:]
    directory = raw.endswith("/") or raw == "."
    anchored = "/" in raw.removesuffix("/")
    pattern = ("**" if raw == "." else raw.strip("/")).encode()
    parts = path.removeprefix("/src/").split("/")
    matches = path.startswith("/src/") and any(
        glob(pattern, "/".join(parts[i:j]).encode())
        for i in range(1 if anchored else len(parts))
        for j in range(i+1, len(parts)+1-int(directory)))
    return matches, include, directory


def selected(rules, path, fault=False):
    for i in reversed(range(len(rules))):
        matches, include, _ = match(rules[i], path)
        if matches:
            return include and (fault or not any(match(r,path)[0] and match(r,path)[2] for r in rules[:i]))
    return True


# Diagnostic is (fileID,path,line,column,description), or None for IsZero.
def normalize(raw, fault=""):
    seen, indices = set(), []
    for i, d in enumerate(raw):
        if d is not None:
            key = d if fault != "path" else d[:1]+d[2:]
            if key in seen:
                continue
            seen.add(key)
        indices.append(i)
    return sorted(indices, key=lambda i: (() if raw[i] is None else raw[i][:-1],
                                          i if fault == "ties" else -i))


def ordered(raw):
    groups = {}
    for i, d in enumerate(raw):
        if d is None or d not in raw[:i]:
            groups.setdefault(d[:-1] if d else (), []).insert(0, i)
    return [i for p in sorted(groups) for i in groups[p]]


def lint_checks(s):
    reference = s.sources["packages/cjlint/src/Reference.cj"]
    known = set(re.findall('"([A-Z0-9.]+)"', next(l for l in reference.splitlines() if "let allRuleIds" in l)))
    texts = ["// x", "// cjlint-ignore -start !"+A, "/* cjlint-ignore -start !"+B+"*/",
             "// cjlint-ignore -end", "// cjlint-ignore\t!"+A, "// cjlint-ignore !"+B+" !UNKNOWN",
             "// cjlint-ignorefoo !"+A]
    events = [directive(t, known) for t in texts]
    s.require(events == [None, (True,False,{A}), (True,False,{B}), (False,True,set()),
                         (False,False,{A}), (False,False,{B}), None], "directive grammar")
    def mask(seq, **kwargs):
        return suppress([events[i] for i in seq], **kwargs)
    s.bfs("nested suppression", [()], lambda x: (x+(i,) for i in range(6) if len(x)<5),
          lambda x: mask(x) == expected_mask([events[i] for i in x]))
    s.negative("FIFO regions", {(2,B)}, mask((1,2,3)), mask((1,2,3), fifo=True))
    s.negative("inclusive closing line", {(1,A)}, mask((1,3)), mask((1,3), inclusive=True))
    cn, = [line for line in reference.splitlines() if "G_DCL_02_public_variable_type" in line and "tr(" in line]
    en, zh = re.findall('"([^"]+)"', cn)[1:]
    s.require((1,en.split(":")[0]) in mask((4,)) and (1,zh.split(":")[0]) not in mask((4,)), cn)
    f = "cjlint/src/Controls.cj"
    s.find(f, "finding.description.split", "fullwidth colon in Chinese G.DCL.02 bypasses !G.DCL.02 and ID exclusions")
    s.require(suppress([directive("// cjlint-ignore -end !"+A, known)]) == {(1,A)}, "orphan end")
    s.find(f, "else if (end && !stack.isEmpty())", "unmatched -end !G.DCL.02 suppresses locally while unmatched -start does nothing")
    def excluded(path, line, column):
        return (not column or column == "12") and path.endswith(".cj") and path in "src/data.cj" and line == "1"
    s.require(excluded("a.cj","1","12") and not excluded("a.cj","1","13"), "config")
    s.find(f, "finding.file.contains(path)", "a.cj also excludes src/data.cj at matching coordinates")
    for rules, path, expected in [
        (["**/m.cj"], "/src/m.cj", False), (["a/**/m.cj"], "/src/a/b/c/m.cj", False),
        (["a/*/m.cj"], "/src/a/b/c/m.cj", True), (["*.cj","!m.cj"], "/src/m.cj", True),
        (["/m.cj"], "/src/a/m.cj", True), (["a/"], "/src/a", True),
        (["a/"], "/src/b/a/m.cj", False), (["a/"], "/src2/a/m.cj", True),
        (["a/?.cj"], "/src/a/m.cj", False), (["."] , "/src/a/m.cj", False)]:
        s.require(selected(rules, path) == expected, (rules, path))
    # Precomputed matches for an independent, forward selection oracle.
    # Columns are input files. All directory matches here are exclusions.
    paths = ("/src/m.cj", "/src/a/m.cj", "/src/a/b/m.cj", "/src/a/b/n.cj", "/src2/m.cj")
    masks = {"a/": "01110", "/m.cj": "10000", "*.cj": "11110", "!m.cj": "11100",
             "a/**/m.cj": "01100", "a/?.cj": "01000", "!**/n.cj": "00010"}
    def selection_ok(history):
        for j, name in enumerate(paths):
            allowed, blocked = True, False
            for rule in history:
                if masks[rule][j] == "1":
                    blocked |= rule.endswith("/")
                    allowed = rule.startswith("!") and not blocked
            if selected(history, name) != allowed:
                return False
        return True
    s.bfs("path masks and directory precedence", [()],
          lambda x: (x+(r,) for r in masks if len(x) < 4), selection_ok)
    path = "/src/a/m.cj"
    pair = ["a/", "!a/m.cj"]
    s.negative("ignore excluded parent", False, selected(pair,path), selected(pair,path,True))
    s.require(not selected(["!a/", "!a/m.cj"], path), "include-only witness")
    s.find(f, "rules[index].directory &&", "two inclusions !a/ and !a/m.cj exclude a/m.cj because the earlier directory include vetoes it")

    ds = [None, (1,"a",1,1,A), (1,"a",1,1,B), (1,"b",1,1,A), (2,"a",1,1,A),
          (1,"a",2,1,A), (1,"a",1,2,A)]
    s.bfs("diagnostic dedup and sort", [()], lambda x: (x+(d,) for d in ds if len(x)<5),
          lambda x: normalize(x) == ordered(x))
    tied = ds[1:3]
    once = [tied[i] for i in normalize(tied)]
    twice = [once[i] for i in normalize(once)]
    s.require(once != twice and twice == tied, "tie reversal")
    s.find("cjlint/src/Report.cj", "return left[1] > right[1]\n    })",
           "two distinct diagnostics at one position flip on repeated normalization (CLI normalizes once)")
    for name, pair in (("ties", ds[1:3]), ("path", ds[1:4:2])):
        s.negative("report "+name, ordered(pair), normalize(pair), normalize(pair,name))


def run(s):
    format_checks(s)
    lint_checks(s)
