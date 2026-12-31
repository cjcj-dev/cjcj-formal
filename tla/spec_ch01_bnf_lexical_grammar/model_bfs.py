"""Breadth-first replay of SpecLexBnf. Each state contains its entire prefix."""

import re
from collections import deque

ALPH = {
    "name": "s_t!h",
    "rawId": "s_t!h",
    "comment": "+-.",
    "decimal": "wfepS!",
    "hex": "wfepS!",
    "digits": "d_!s",
    "binding": range(15),
    "break": ";ucipme",
    "lineHole": "i;n!",
    "multiHole": "i;n!",
    "raw2": "th$!in",
    "line": "te$!in",
    "triple": "te$!in",
    "rune": "te$!in",
}
BOUND = {"comment": 6, "binding": 2, "break": 1}
LANGUAGE = {  # ! invalid, $ matching end, i valid hole or item, h hard word / short fence
    "name": r"(?:s|[_h][s_th])[s_th]*",
    "rawId": r"(?:[sh]|_[s_th])[s_th]*",
    "digits": r"d[d_]*s?",
    "decimal": r"(?:we|w?fe?)S?",
    "hex": r"(?:w|w?f)p",
    "line": r"[tei]*\$",
    "triple": r"n[tein]*\$",
    "raw2": r"[th!in]*\$",
    "rune": r"[te]\$",
    "lineHole": r";*i(?:;+i)*;*",
    "multiHole": r"[;n]*i(?:[;n]+i)*[;n]*",
    "break": r"[;ucipe]",
}


def oracle(m, word):
    if m == "comment":
        return word.count("-") == 1 + word.count("+") and all(
            word[:i].count("-") <= word[:i].count("+") for i in range(len(word))
        )
    if m == "binding":
        return (
            len(word) == 2
            and word[1] != 0
            and (word[0] != word[1] or word[0] in (1, 2, 3, 4, 6, 7, 8, 11, 12, 13, 14))
        )
    return re.fullmatch(LANGUAGE[m], "".join(word)) is not None


def step(m, q, x, fault):
    if q < 0:
        return -1
    if m == "comment":
        if q == 0:
            return -1
        if x == "-":
            return 0 if fault == 1 else q - 1
        return q + (x == "+")
    if m in ("name", "rawId"):
        if x == "!" or (not q and x == "t"):
            return -1
        return 1 if not q and (x == "_" or (m == "name" and x == "h")) else 2
    if m == "digits":
        return ({"d": 1}, {"d": 1, "_": 1, "s": 2}, {})[q].get(x, -1)
    if m in ("decimal", "hex"):
        exp = "e" if m == "decimal" else "p"
        moves = [{"w": 1, "f": 2}, {"f": 2, exp: 3}, {exp: 3}, {}, {}]
        if m == "decimal":
            moves[2]["S"] = moves[3]["S"] = 4
        return moves[q].get(x, -1)
    if m.endswith("Hole"):
        if x == "!" or (x == "n" and m == "lineHole"):
            return -1
        if x == "i":
            return -1 if q == 1 else 1
        return 2 if q else 0
    if m == "binding":
        if not q:
            return x + 1
        if not x or (q - 1 == x and x in (0, 5, 9, 10)):
            return -1
        return 16 if q - 1 < x else 17
    if m == "break":
        return int(x != "m")
    if q == 3:
        return -1
    if m == "triple" and not q:
        return 1 if x == "n" else -1
    if x == "$":
        return -1 if m == "rune" and q != 1 else 3
    if m == "raw2":
        return 1
    if x == "!" or (m != "triple" and x == "n") or (m == "rune" and (q or x == "i")):
        return -1
    return 1


def bfs(fault=0):
    accepting = {
        "comment": {0},
        "name": {2},
        "rawId": set() if fault == 2 else {2},
        "decimal": {2, 3, 4},
        "hex": {3},
        "break": {1},
        "binding": {16, 17},
        "digits": {1, 2},
        "lineHole": {1, 2},
        "multiHole": {1, 2},
    }
    queue = deque((m, (), int(m == "comment")) for m in ALPH)
    seen = set()
    outcomes = set()
    while queue:
        m, w, q = queue.popleft()
        if (m, w, q) in seen:
            continue
        seen.add((m, w, q))
        accepted = q in accepting.get(m, {3})
        outcomes.add((m, accepted))
        if accepted != oracle(m, w):
            direction = "Soundness" if accepted else "Completeness"
            if (fault, direction) in ((1, "Soundness"), (2, "Completeness")):
                print(f"[CONTROL] BFS {direction} violated by {m} {w}")
                return
            raise AssertionError((direction, m, w, q))
        if accepted and m == "binding" and (q == 16) != (w[1] > w[0]):
            raise AssertionError(("Grouping", w, q))
        if len(w) < BOUND.get(m, 4):
            queue.extend((m, w + (x,), step(m, q, x, fault)) for x in ALPH[m])
    if fault or len(outcomes) != 2 * len(ALPH):
        raise AssertionError("Missed mutation or empty outcome class")
    print(f"[PASS] BFS Soundness + Completeness, {len(seen)} distinct states")
    return len(seen)
