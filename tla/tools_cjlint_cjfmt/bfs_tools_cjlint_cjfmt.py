#!/usr/bin/env python3
"""Finite, deterministic logic checks. No source files, tools or fixtures needed."""
from collections import deque
from itertools import product
import re
from typing import NamedTuple


def check(ok, prop, witness):
    if not ok:
        raise AssertionError(f"{prop}: {witness!r}")


def negative(name, correct, mutant, expected):
    """A control only passes if its unmutated twin satisfies the same oracle."""
    check(correct == expected, name + " baseline", (correct, expected))
    check(mutant != expected, name + " survived", mutant)
    print(f"[CONTROL] {name} detected")


def words(alphabet, limit):
    for n in range(limit + 1):
        yield from product(alphabet, repeat=n)


# cjfmt. Offsets are abstracted by retaining the exact gap before each lexeme.
# A quoted leaf can hide braces or apparent directives. No escapes in this grammar.
TOKEN = re.compile(r'(?P<comment>//[^\r\n]*|/\*.*?\*/)|(?P<string>"[^"\n]*")|'
                   r'(?P<id>[a-z]+)|(?P<brace>[{}])', re.S)
SPACE = " \t\r\n\v\f"


def lex(source):
    result = []
    cursor = 0
    for m in TOKEN.finditer(source):
        gap = source[cursor:m.start()]
        check(not gap.strip(SPACE), "outside grammar", source)
        result.append((gap, m.lastgroup, m.group()))
        cursor = m.end()
    check(not source[cursor:].strip(SPACE), "unlexed suffix", source)
    return result


def comment_key(t):
    if t.startswith("//"):
        return t.rstrip(SPACE)
    doc = t.startswith("/**") and len(t) > 4
    body = t[3 if doc else 2:-2]
    if "/*" in body:
        return t
    lines = body.replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        line = line.strip(SPACE)
        if i and line.startswith("*"):
            line = line[1:].lstrip(SPACE)
        lines[i] = line
    return ("/**" if doc else "/*") + "\n".join(lines).strip(SPACE)


def print_comment(t, continuation):
    if t.startswith("//"):
        return t.rstrip(SPACE)
    if "/*" in t[2:-2] or t == "/**/":
        return t
    opener = "/**" if t.startswith("/**") else "/*"
    body = t[len(opener):-2]
    if not body.strip(SPACE):
        return opener + " */"
    rows = body.replace("\r\n", "\n").split("\n")
    if len(rows) == 1:
        return opener + " " + body.strip(SPACE) + " */"
    out = [opener + (" " + rows[0].strip(SPACE)).rstrip(SPACE)]
    for i, row in enumerate(rows[1:], 1):
        content = row.strip(SPACE).removeprefix("*").lstrip(SPACE)
        if i == len(rows) - 1 and not content:
            break
        out.append(" *" + (" " + content if content else ""))
    return continuation.join(out + [" */"])


class Syntax(NamedTuple):
    valid: bool
    shape: tuple
    code: tuple
    comments: tuple


def parse(items):
    level = 0
    shape, code, comments = [], [], []
    for _, kind, t in items:
        if kind == "comment":
            comments.append(comment_key(t))
            continue
        code.append((kind, t))
        if t != "}":
            shape.append("Block" if t == "{" else "Stmt")
        level += (t == "{") - (t == "}")
        if level < 0:
            return Syntax(False, (), (), ())
    return Syntax(level == 0, tuple(shape), tuple(code), tuple(comments))


def same_program(before, after, skip=None):
    return all(getattr(before, key) == getattr(after, key)
               for key in Syntax._fields if key != skip)


def render(items, width, nl, bug=None):
    chunks = []
    prev = ""
    depth = 0
    for gap, kind, t in items:
        depth -= t == "}"
        indent = " " * (depth * width)
        if prev:
            if prev == "{" and t == "}":
                sep = ""
            elif prev == "{" or t == "}":
                sep = nl
            elif prev.startswith("/") or kind == "comment":
                lines = gap.count("\n")
                sep = nl * min(2, max(1, lines)) if lines or prev.startswith("//") else " "
            else:
                sep = nl * (2 if gap.count("\n") >= 2 else 1)
            if bug == "join" and prev.startswith("//"):
                sep = " "
            chunks.append(sep)
            if sep.endswith(nl):
                chunks.append(indent + (" " * width if bug == "late" and t == "}" else ""))
        chunks.append(print_comment(t, nl + indent) if kind == "comment" else t)
        depth += t == "{"
        prev = t
    return "".join(chunks).rstrip(SPACE) + nl


def format_text(source, width, nl, bug=None):
    items = lex(source)
    before = parse(items)
    if not items or not before.valid:
        return source
    candidate = render(items, width, nl, bug)
    if bug == "drift":
        candidate += source[len(source.rstrip(SPACE)):]
    return candidate if same_program(before, parse(lex(candidate))) else source


def block_inputs():
    """BFS over balanced prefixes, pruning only unclosable prefixes."""
    queue = deque([((), 0)])
    while queue:
        prefix, depth = queue.popleft()
        if depth == 0:
            yield prefix
        if len(prefix) < 5:
            for t in ("{", "}", "x", "y", "// c  ", "/*d*/"):
                new = depth + (t == "{") - (t == "}")
                if 0 <= new <= 5 - len(prefix) - 1:
                    queue.append((prefix + (t,), new))


def layout_ok(items, width, nl):
    opens = closes = 0
    prev = ""
    for gap, _, t in items:
        closes += t == "}"
        if not prev:
            if gap:
                return False
        elif prev == "{" and t == "}":
            if gap:
                return False
        elif "\n" in gap:
            if gap not in (nl + " " * (width * (opens - closes)),
                           nl * 2 + " " * (width * (opens - closes))):
                return False
        elif (gap != " " or prev == "{" or t == "}" or prev.startswith("//")
              or not (prev.startswith("/") or t.startswith("/"))):
            return False
        opens += t == "{"
        prev = t
    return opens == closes


def interleaved(items):
    return [(k, comment_key(t) if k == "comment" else t) for _, k, t in items]


def check_formatter():
    total = changed = 0
    for seq in block_inputs():
        for sep in ("  ", "\n   ", "\r\n\r\n\r\n "):
            source = "   " + "".join(t + ("\n" if t.startswith("//") else sep) for t in seq)
            raw = lex(source)
            check(tuple(t for _, _, t in raw) == seq, "input lexing", source)
            before = parse(raw)
            for width, nl in product((0, 2, 4), ("\n", "\r\n")):
                first = format_text(source, width, nl)
                output = lex(first)
                witness = (source, width, nl, first)
                check(before.valid and parse(output) == before, "syntax and keys", witness)
                check(interleaved(output) == interleaved(raw), "attachment order", witness)
                check(layout_ok(output, width, nl), "indentation", witness)
                check(not seq or first == first.rstrip(SPACE) + nl, "final break", witness)
                check(format_text(first, width, nl) == first, "fixed point", witness)
                total += 1
                changed += first != source
    for source in (" } x {", "{ // c\n", " \n "):
        check(format_text(source, 2, "\n") == source, "fallback", source)
    literal = '{ "// } /*" /*doc*/ }'
    check(format_text(literal, 2, "\n") == '{\n  "// } /*" /* doc */\n}\n', "literal", literal)
    check(0 < changed < total, "nontrivial pass", changed)
    print(f"[PASS] formatter {total} runs, {changed} changed")

    # Exhaust a second corpus including decorative stars. Classify *all*
    # departures from one-pass stability and require convergence on pass two.
    cases = unstable = 0
    corpus = {opener + "\r\n".join(rows) + "*/"
              for opener in ("/*", "/**")
              for rows in words(("", " ", "*", "* x", "x", "**"), 3) if rows}
    for t, nl in product(sorted(corpus), ("\n", "\r\n")):
        rows = t[3 if t.startswith("/**") and len(t) > 4 else 2:-2].split("\r\n")
        first = format_text(t, 4, nl)
        second = format_text(first, 4, nl)
        check(comment_key(t) == comment_key(first.rstrip()) == comment_key(second.rstrip()),
              "multiline keys", (t, first, second))
        check(second == format_text(second, 4, nl), "second fixed point", (t, second))
        expected = len(rows) == 2 and not rows[0].strip() and rows[1] == "*"
        check((first != second) == expected, "decorative star boundary", (t, first, second))
        cases += 1
        unstable += first != second
    check(unstable > 0, "missing star witness", unstable)
    print(f"[PASS] {cases} block comments, [FIND] {unstable} require a second pass")


def formatter_controls():
    before = parse(lex("x /* a */ y // b"))
    faults = dict(valid=False, shape=("Other",), code=before.code[::-1],
                  comments=before.comments[::-1])
    for field, value in faults.items():
        bad = before._replace(**{field: value})
        negative("skip " + field, same_program(before, bad), same_program(before, bad, field), False)
    for field in ("code", "comments"):
        bad = before._replace(**{field: getattr(before, field)[:-1]})
        negative("lose last " + field, same_program(before, bad),
                 same_program(before, bad, field), False)
    items = lex("{ x }")
    negative("late dedent", layout_ok(lex(render(items, 2, "\n")), 2, "\n"),
             layout_ok(lex(render(items, 2, "\n", "late")), 2, "\n"), True)
    items = lex("// c\nx")
    negative("line comment swallows token", parse(lex(render(items, 2, "\n"))),
             parse(lex(render(items, 2, "\n", "join"))), parse(items))

    def stable(bug):
        first = format_text("x", 2, "\n", bug)
        return format_text(first, 2, "\n", bug) == first

    negative("accumulating trailing breaks", stable(None), stable("drift"), True)
    moved = parse(lex("/* a */ x y // b"))
    check(same_program(before, moved) and interleaved(lex("x /* a */ y // b")) !=
          interleaved(lex("/* a */ x y // b")), "guard projection witness", moved)
    print("[FIND] sameProgram alone cannot detect movement across code")


# cjlint. The two selected rules run separate preorder walks. A node tag
# abstracts modifier/type/name predicates already computed by the frontend.
DCL, NAM = "G.DCL.02", "G.NAM.04"
RULES = (DCL, NAM)
PATH = "src/a.cj"


class Finding(NamedTuple):
    file_id: int
    path: str
    line: int
    col: int
    description: str
    kind: str = "default"
    end: int = 9
    zero: bool = False  # abstract Position.IsZero(), independent of file ID


def finding(rule, line, col=1):
    return Finding(1, PATH, line, col, rule + ": message", rule)


def walk(tree, selected, bug=None):
    """tree is a preorder forest of (depth, tag) with implicit file root."""
    result = []
    for rule in RULES:
        if rule not in selected and bug != "disabled":
            continue
        i = 0
        while i < len(tree):
            depth, tag = tree[i]
            if rule == DCL and tag in ("var", "BadFn"):
                result.append(finding(rule, i + 1, 3))  # identifier position
            if rule == NAM and tag in ("BadFn", "privateBadFn"):
                result.append(finding(rule, i + 1))
            i += 1
            if tag == "var" and bug != "descend":
                while i < len(tree) and tree[i][0] > depth:
                    i += 1
    return result


def expected_walk(tree, selected):
    ancestors, result = [], []
    for i, (depth, tag) in enumerate(tree):
        del ancestors[depth:]
        if "var" not in ancestors:
            for rule in {"var": (DCL,), "BadFn": RULES, "privateBadFn": (NAM,), "ok": ()}[tag]:
                if rule in selected:
                    result.append(finding(rule, i + 1, 3 if rule == DCL else 1))
        ancestors.append(tag)
    return sorted(result, key=lambda f: RULES.index(f.kind))


def directives(source, bug=None):
    # Scan lexer comments only, remembering the opening line of each token.
    regions, stack = [], []
    line = 1
    for gap, kind, t in lex(source):
        line += gap.count("\n")
        start_line = line
        line += t.count("\n")
        if kind != "comment" and bug != "strings":
            continue
        idx = t.find("cjlint-ignore")
        if idx == -1:
            continue
        text = t[idx:].split("\n", 1)[0].replace("\t", " ")
        if text != "cjlint-ignore" and not text.startswith("cjlint-ignore "):
            continue
        parts = text.split(" ")
        ids = {w[1:].replace("*/", "") for w in parts if w.startswith("!")} & set(RULES)
        if "-start" in parts:
            stack.append((start_line, ids))
        elif "-end" in parts and stack:
            begin, rules = stack.pop(0 if bug == "fifo" else -1)
            if begin < start_line:
                regions.append((begin, start_line, rules))
        else:
            regions.append((start_line, 0, ids))
    return regions


def retain(f, regions, excludes=(), bug=None):
    rule = f.description.split(":", 1)[0]
    for begin, end, rules in regions:
        if (rule in rules or bug == "all") and (
                f.line == begin or begin < f.line < end or
                (bug == "inclusive" and end and f.line == end)):
            return False
    for key, path, line, column in excludes:
        path = path.replace("\\", "/")
        if key != rule or (column and column != str(f.col) and bug != "column"):
            continue
        if path.endswith(".cj") and path in f.path and line == str(f.line):
            return False
    return True


# Independent oracle: labels describe a token's meaning before serialization.
# For each open, find its matching close by forward depth, without a stack.
EVENTS = (
    ("x", "", ()),
    ('"cjlint-ignore !G.NAM.04 "', "", ()),
    ("// cjlint-ignorex !G.DCL.02", "", ()),
    ("// cjlint-ignore !UNKNOWN", ".", ()),
    ("// cjlint-ignore !G.DCL.02", ".", (DCL,)),
    ("/* cjlint-ignore\t!G.NAM.04*/", ".", (NAM,)),
    ("// cjlint-ignore !G.DCL.02 !G.NAM.04", ".", RULES),
    ("// cjlint-ignore -start !G.DCL.02", "+", (DCL,)),
    ("// cjlint-ignore -start !G.NAM.04", "+", (NAM,)),
    ("// cjlint-ignore -end", "-", ()),
)
CODE, STRING, INVALID, UNKNOWN, LOCAL_D, LOCAL_N, BOTH, OPEN_D, OPEN_N, CLOSE = range(len(EVENTS))


def suppressed(events):
    expected = set()
    for i, event in enumerate(events, 1):
        _, tag, rules = EVENTS[event]
        if tag == ".":
            expected.update((r, i) for r in rules)
        elif tag == "+":
            depth = 1
            for j, nxt in enumerate(events[i:], i + 1):
                depth += (EVENTS[nxt][1] == "+") - (EVENTS[nxt][1] == "-")
                if not depth:
                    expected.update(product(rules, range(i, j)))
                    break
    return expected


def check_controls():
    total = 0
    for events in words(range(len(EVENTS)), 4):
        source = "\n".join(EVENTS[e][0] for e in events)
        rules = directives(source)
        actual = {(r, line) for r in RULES for line in range(1, len(events) + 2)
                  if not retain(finding(r, line), rules)}
        check(actual == suppressed(events), "ignore ranges", (source, rules, actual))
        total += 1
    same_line = "/* cjlint-ignore -start !G.DCL.02 */ /* cjlint-ignore -end */"
    check(not directives(same_line), "zero length region", same_line)
    both = "// cjlint-ignore -end -start !G.DCL.02\n// cjlint-ignore -end"
    check(directives(both) == [(1, 2, {DCL})], "start takes precedence", both)
    multiline = "/* note\n cjlint-ignore !G.NAM.04 */"
    check(directives(multiline) == [(1, 0, {NAM})], "opening line", multiline)
    f = finding(DCL, 2, 3)
    configs = 0
    for key, path, line, col in product(RULES, ("src\\a.cj", "a.cj", "b.cj", "a"),
                                        ("", "1", "2"), ("", "1", "3")):
        want = key == DCL and path in ("src\\a.cj", "a.cj") and line == "2" and col in ("", "3")
        entry = (key, path, line, col)
        check(retain(f, [], [entry]) == (not want), "config filter", entry)
        configs += 1
    print(f"[PASS] suppression {total} histories, {configs} config entries")


def normalize(batch, bug=None):
    seen, indexed = set(), []
    for i, f in enumerate(batch):
        key = (f.file_id, "" if bug == "path" else f.path, f.line, f.col,
               "" if bug == "description" else f.description)
        if not f.zero or bug == "zero":
            if key in seen and bug != "duplicates":
                continue
            seen.add(key)
        tie = i if bug == "ties" else -i
        rank = (0, tie) if f.zero else (1, f.file_id, f.path, f.line, f.col, tie)
        indexed.append((rank, f))
    return [f for _, f in sorted(indexed)]


def report_oracle(batch):
    # Pairwise first occurrence. Group survivors by position, then pop in
    # reverse emission order. Zero positions have no uniqueness requirement.
    groups, zero = {}, []
    for i, f in enumerate(batch):
        if f.zero:
            zero.append(f)
        elif not any(not prior.zero and prior[:5] == f[:5] for prior in batch[:i]):
            groups.setdefault(f[:4], []).append(f)
    out = zero[::-1]
    for position in sorted(groups):
        out.extend(reversed(groups[position]))
    return out


def check_reports():
    a = finding(DCL, 2)
    z = a._replace(zero=True, file_id=0, line=0, col=0)
    alphabet = (a, a._replace(kind="other", end=12), finding(NAM, 2), finding(DCL, 1),
                finding(DCL, 2, 3), a._replace(path="src/b.cj"), a._replace(file_id=2),
                a._replace(file_id=0), z, z._replace(description="other"))
    total = 0
    for batch in words(alphabet, 4):
        check(normalize(batch) == report_oracle(batch), "report order/identity", batch)
        total += 1
    for bug, batch in (("duplicates", [a, a]), ("path", [a, alphabet[5]]),
                       ("description", [a, alphabet[2]]), ("zero", [z, z]),
                       ("ties", [a, alphabet[2]])):
        negative("report " + bug, normalize(batch), normalize(batch, bug), report_oracle(batch))
    print(f"[PASS] diagnostic normalization {total} batches")


def check_pipeline():
    total = 0
    queue = deque([()])
    while queue:
        tree = queue.popleft()
        if len(tree) < 3:
            for depth in range(tree[-1][0] + 2 if tree else 1):
                for tag in ("ok", "BadFn", "privateBadFn", "var"):
                    queue.append(tree + ((depth, tag),))
        for selected in ((), (DCL,), (NAM,), RULES):
            got, want = walk(tree, selected), expected_walk(tree, selected)
            check(got == want, "rule traversal", (tree, selected, got))
            for events in ((), (LOCAL_D, LOCAL_N), (OPEN_D, LOCAL_N, CLOSE), (OPEN_N, LOCAL_D, CLOSE)):
                ignores = directives("\n".join(EVENTS[e][0] for e in events))
                hidden = suppressed(events)
                # Duplicate emissions and a virtual file test both pipeline gates.
                batch = got + got + [finding(NAM, 1)._replace(path="plugin.cj")]
                actual = normalize([f for f in batch if f.path == PATH and retain(f, ignores)])
                expected = report_oracle([f for f in want if (f.kind, f.line) not in hidden])
                check(actual == expected, "end-to-end report", (tree, selected, events, actual))
                total += 1
    print(f"[PASS] rule selection, AST walk, filter and report {total} combinations")


def lint_controls():
    tree = ((0, "var"), (1, "BadFn"), (0, "BadFn"))
    for bug in ("disabled", "descend"):
        negative("walk " + bug, walk(tree, (NAM,)), walk(tree, (NAM,), bug),
                 expected_walk(tree, (NAM,)))
    nested = "\n".join(EVENTS[i][0] for i in (OPEN_D, OPEN_N, CLOSE, CLOSE))
    for bug, source, f in (("fifo", nested, finding(DCL, 3)),
                           ("strings", EVENTS[STRING][0], finding(NAM, 1)),
                           ("all", EVENTS[LOCAL_D][0], finding(NAM, 1)),
                           ("inclusive", nested, finding(NAM, 3))):
        negative("ignore " + bug, retain(f, directives(source)),
                 retain(f, directives(source, bug), bug=bug), bug != "fifo")
    f = finding(DCL, 1)
    config = [(DCL, PATH, "1", "2")]
    negative("ignore config column", retain(f, [], config), retain(f, [], config, "column"), True)

    local = directives(EVENTS[LOCAL_D][0])
    zh = f._replace(description="G.DCL.02：消息")
    matching = [(DCL, PATH, "1", "")]
    for ignores, config in ((local, []), ([], matching)):
        check(not retain(f, ignores, config) and retain(zh, ignores, config), "locale witness", zh)
    print("[FIND] fullwidth colon bypasses both rule-ID filters")
    unmatched = directives("// cjlint-ignore -end !G.DCL.02")
    check(not retain(f, unmatched) and retain(f, directives(EVENTS[OPEN_D][0])), "unpaired markers", f)
    print("[FIND] unmatched end with ID acts locally, unmatched start is discarded")
    check(not retain(f._replace(path="src/data.cj"), [], [(DCL, "a.cj", "1", "")]),
          "substring witness", f)
    print("[FIND] exclusion a.cj also matches src/data.cj")
    other = finding(NAM, 1)
    check(normalize(normalize([f, other])) != normalize([f, other]), "reverse ties", (f, other))
    print("[INFO] reversing twice would flip ties; since v0.0.10 only raw emissions are reversed")


if __name__ == "__main__":
    check_formatter()
    formatter_controls()
    check_controls()
    check_reports()
    check_pipeline()
    lint_controls()
    print("[PASS] all bounded invariants and negative controls")
