"""Position-preserving Cangjie token trees and decision expressions."""

import hashlib
import re
from bisect import bisect_left
from dataclasses import dataclass

from inventory import delimiters, lex  # registers the read-only engine path
from symbol_coverage import BLOCK, ESC, TOKEN


@dataclass(slots=True)
class Node:
    word: str
    line: int
    end: int
    parts: list = None


# The inventory lexer enters string interpolation and drops literals. For VC
# expressions keep the surrounding literal as a single value instead.
def literal_end(src, i, word):
    if word.startswith("#"):
        return src.index(word[-1] + word[:-1], i) + len(word)
    while m := ESC.search(src, i):
        i = m.end()
        if m[0] == "\\":
            i += 1
        elif m[0] == "${":
            depth = 1
            while depth:
                t = TOKEN.search(src, i)
                i = t.end()
                if t[0][0] in "'\"" or t[0].startswith("#") and len(t[0]) > 1:
                    i = literal_end(src, i, t[0])
                elif t[0] == "/*":
                    i = comment_end(src, i)
                else:
                    depth += (t[0] == "{") - (t[0] == "}")
        elif src.startswith(word, m.start()):
            return m.start() + len(word)
    raise ValueError("unterminated string")


def comment_end(src, i):
    depth = 1
    while depth:
        t = BLOCK.search(src, i)
        depth += 1 if t[0] == "/*" else -1
        i = t.end()
    return i


OPS = {
    "==",
    "!=",
    "<=",
    ">=",
    "<-",
    "..",
    "<<",
    ">>",
    "++",
    "--",
    "+=",
    "-=",
    "*=",
    "/=",
    "%=",
    "->",
    "|>",
    "..=",
    "<<=",
    ">>=",
}


def code_pairs(ws):
    pairs = delimiters(ws)
    clean = ws.copy()
    for i, w in enumerate(ws[:-1]):
        if w == "quote" and ws[i + 1] == "(" and i + 1 in pairs:
            for j in range(i + 2, pairs[i + 1]):
                clean[j] = ""
    return delimiters(clean)


def tokens(src, start):
    i = 0
    lines = [m.start() for m in re.finditer("\n", src)]
    words = []
    loc = []
    prev = -1
    while t := TOKEN.search(src, i):
        w = t[0]
        a = t.start()
        i = t.end()
        if w.startswith("//"):
            continue
        if w == "/*":
            i = comment_end(src, i)
            continue
        if w[0] in "'\"" or w.startswith("#") and len(w) > 1:
            i = literal_end(src, i, w)
            w = src[a:i]
            if prev == a and words[-1] in ("r", "b"):
                w = words.pop() + w
                loc.pop()
        if prev == a and words[-1] + w in OPS:
            w = words.pop() + w
            loc.pop()
        words.append(w)
        prev = i
        loc.append((start + bisect_left(lines, a), start + bisect_left(lines, i - 1)))
    pairs = code_pairs(words)

    def group(i, end):
        out = []
        while i < end:
            w = words[i]
            j = i
            children = None
            if w in ("(", "[", "{"):
                j = pairs[i]
                children = [] if i and words[i - 1] == "quote" else group(i + 1, j)
                w += words[j]
            out.append(Node(w, loc[i][0], loc[j][1], children))
            i = j + 1
        return out

    return group(0, len(words))


def bodies(src, rows):
    # Use engine coordinates and brace pairs; never pick the next declaration's body.
    ws, ps = lex(src)
    mates = code_pairs(ws)
    lines = [0] + [m.end() for m in re.finditer("\n", src)] + [len(src) + 1]
    for row in rows:
        if not row["has_body"]:
            continue
        off = lines[row["line"] - 1] + row["column"] - 1
        j = bisect_left(ps, off)
        while j < len(ws) and ps[j] < lines[row["end_line"]]:
            if (
                ws[j] == "{"
                and j in mates
                and ps[mates[j]] >= lines[row["end_line"] - 1]
                and ps[mates[j]] < lines[row["end_line"]]
            ):
                if " ".join(src[off : ps[j]].split()) == row["signature"]:
                    body = tokens(
                        src[ps[j] + 1 : ps[mates[j]]], row["line"] + src.count("\n", off, ps[j])
                    )
                    # Local declarations get their own anchors and bodies.
                    for block in walk(body):
                        for ix, item in enumerate(block):
                            if item.word == "func":
                                child = next((p for p in block[ix + 1 :] if p.word == "{}"), None)
                                if child:
                                    child.parts = []
                    yield row, body
                    break
            j += 1
        else:
            raise ValueError(row)


def walk(nodes):
    yield nodes
    for i, n in enumerate(nodes):
        if n.parts and not (i and nodes[i - 1].word == "quote"):
            yield from walk(n.parts)


def words(ns):
    return [n.word for n in ns]


def render(ns):
    s = ""
    for n in ns:
        w = n.word
        if n.parts is not None:
            w = w[0] + render(n.parts) + w[1]
        if s and (s[-1].isalnum() or s[-1] == "_") and (w[0].isalnum() or w[0] == "_"):
            s += " "
        s += w
    return s


def split(ns, sep):
    last = 0
    for i, n in enumerate(ns):
        if n.word == sep:
            yield ns[last:i]
            last = i + 1
    yield ns[last:]


def statements(ns):
    last = 0
    for i, n in enumerate(ns):
        if n.word == ";":
            if i > last:
                yield ns[last:i]
            last = i + 1
        elif (
            i > last
            and n.line > ns[i - 1].end
            and n.word not in (".", "else", "{}", "&&", "||", "??", "+", "|>", "catch", "finally")
            and ns[i - 1].word not in ("=", "=>", "&&", "||", "??", ",", "+", "|>", ".")
        ):
            yield ns[last:i]
            last = i
    if last < len(ns):
        yield ns[last:]


CMP = ("==", "!=", "<", ">", "<=", ">=")
NEG = {"==": "!=", "!=": "==", "<": ">=", ">": "<=", "<=": ">", ">=": "<"}


def expr(ns):
    """Parse logic and relations. External calls are values at this program point."""
    if len(ns) == 1 and ns[0].word == "()" and ns[0].parts:
        return expr(ns[0].parts)
    w = words(ns)
    for op in ["||", "&&"]:
        if op in w:
            return [op, *[expr(part) for part in split(ns, op)]]
    if "<-" in w and w[0] == "let":
        k = w.index("<-")
        if w[1] == "Some" and k == 3 and re.search(r"\b[A-Z]\w*\(", render(ns[2:3])):
            return ["bool", render(ns)]
        if w[1] in ("Some", "None"):
            e = ["tag", render(ns[k + 1 :])]
            return e if w[1] == "Some" else ["!", e]
        return ["bool", render(ns)]
    comps = [i for i, v in enumerate(w) if v in CMP]
    # Generic argument lists are not ordering tests.
    if len(comps) > 1:
        comps = [i for i in comps if w[i] not in ("<", ">")]
    if len(comps) == 1 and 0 < comps[0] < len(ns) - 1:
        k = comps[0]
        a, b = render(ns[:k]), render(ns[k + 1 :])
        if w[k] in ("==", "!=") and b in ("None", "true", "false"):
            e = ["tag", a] if b == "None" else expr(ns[:k])
            return e if (b == "true") == (w[k] == "==") else ["!", e]
        return [w[k], a, b]
    if w and w[0] == "!":
        return ["!", expr(ns[1:])]
    if len(w) >= 4 and w[-3] == "." and w[-1] == "()" and not ns[-1].parts:
        name = render(ns[:-3])
        if w[-2] == "isSome":
            return ["tag", name]
        if w[-2] == "isNone":
            return ["!", ["tag", name]]
        if w[-2] == "isEmpty":
            return ["==", name + ".size", "0"]
    return ["bool", render(ns)]


def action(ns):
    # Name the immediate instruction on an edge, not the effect of a
    # possibly throwing call or the final result of a nested decision.
    s = next(statements(ns), [])
    if not s:
        return "join"
    if s[0].word in ("if", "for", "while", "match"):
        s = s[:2]
    instruction = render(s)
    if len(instruction) > 160:
        return instruction[:120] + "..." + hashlib.sha256(instruction.encode()).hexdigest()
    return instruction


def chain(ns, i):
    rules = []
    while i + 2 < len(ns) and words(ns[i : i + 3]) == ["if", "()", "{}"]:
        arm = ns[i + 2].parts
        rules.append((expr(ns[i + 1].parts), action(arm)))
        i += 3
        if i < len(ns) and ns[i].word == "else":
            i += 1
            if i < len(ns) and ns[i].word == "{}":
                return rules, action(ns[i].parts)
            continue
        if arm and arm[0].word in ("throw", "return", "break", "continue") and len(rules) < 6:
            if i < len(ns) and ns[i].word == ";":
                i += 1
            if i < len(ns) and ns[i].word == "if":
                continue
            if i < len(ns) and ns[i].word in ("return", "throw", "continue", "break"):
                return rules, action(ns[i:])
        break
    return rules, "join"


def cases(block, subject):
    rules = []
    for part in list(split(block, "case"))[1:]:
        w = words(part)
        if "=>" not in w:
            return [], ""
        k = w.index("=>")
        body = action(part[k + 1 :])
        pattern = part[:k]
        if render(pattern) == "_":
            return rules, body
        if (
            subject
            and re.fullmatch(r"[a-z]\w*", render(pattern))
            and render(pattern) not in ("true", "false")
        ):
            return rules, body
        if not subject:
            cond = expr(pattern)
        else:
            tests = []
            where = None
            if "where" in words(pattern):
                pattern, guard = split(pattern, "where")
                where = expr(guard)
            for p in split(pattern, "|"):
                name = render(p)
                if re.fullmatch(r"Some\((?:\w+|_)\)", name) and not name[5:6].isupper():
                    test = ["tag", subject]
                elif name.startswith("Some((") and re.fullmatch(r"Some\(\([a-z_][\w,]*\)\)", name):
                    test = ["tag", subject]
                elif name == "None":
                    test = ["!", ["tag", subject]]
                elif re.fullmatch(r'\d+|[rb]?\x27.*\x27|".*"|true|false', name):
                    test = ["==", subject, name]
                elif re.fullmatch(r"(?:\w+\.)*[A-Z]\w*(?:\([a-z_]\w*\))?", name):
                    test = ["==", "discriminant(" + subject + ")", "enum::" + name.split("(")[0]]
                else:
                    test = ["bool", subject + " matches " + name]
                tests.append(test)
            cond = ["||", *tests] if len(tests) > 1 else tests[0]
            if where is not None:
                cond = ["&&", cond, where]
        rules.append((cond, body))
    return rules, "unmatched"


def for_test(parts):
    w = words(parts)
    if "in" not in w:
        return None
    k = w.index("in")
    end = w.index("where") if "where" in w else len(w)
    seq = parts[k + 1 : end]
    var = render(parts[:k])
    sep = "..=" if "..=" in words(seq) else ".."
    if sep in words(seq) and ":" not in words(seq):
        a, b = split(seq, sep)
        test = ["&&", [">=", var, render(a)], ["<=" if sep == "..=" else "<", var, render(b)]]
    else:
        test = ["tag", "next(" + render(seq) + ")"]
    if end < len(w):
        test = ["&&", test, expr(parts[end + 1 :])]
    return test


def regions(nodes):
    for ns in walk(nodes):
        for i, n in enumerate(ns):
            if n.word in ("if", "while", "for") and words(ns[i + 1 : i + 3]) == ["()", "{}"]:
                cond = ns[i + 1].parts
                arm = ns[i + 2].parts
                if n.word == "if":
                    rules, other = chain(ns, i)
                else:
                    test = for_test(cond) if n.word == "for" else expr(cond)
                    if not test:
                        continue
                    rules, other = [(test, action(arm))], "skip body"
                yield n.word, n.line, rules, other
            if n.word == "match" and i + 1 < len(ns):
                j = i + 1
                subject = ""
                if ns[j].word == "()":
                    subject = render(ns[j].parts)
                    j += 1
                if j < len(ns) and ns[j].word == "{}":
                    rules, other = cases(ns[j].parts, subject)
                    if rules:
                        yield "match", n.line, rules, other
