"""Position-preserving Cangjie token trees. Adapted from vcgen_tools/syntax.py."""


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
    quoted: str = ""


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
    offsets = []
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
                offsets.pop()
        if prev == a and words[-1] + w in OPS:
            w = words.pop() + w
            loc.pop()
            offsets.pop()
        offsets.append(a)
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
            quoted = src[offsets[i]+1:offsets[j]] if children == [] and i and words[i-1] == "quote" else ""
            out.append(Node(w, loc[i][0], loc[j][1], children, quoted))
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
            w = w[0] + (n.quoted or render(n.parts)) + w[1]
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
