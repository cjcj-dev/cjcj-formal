"""Explicit-state mirror of LexParseRecovery, plus an independent step oracle."""
from collections import deque
from typing import NamedTuple

SYNC = {"keep", "take"}
STRINGS = {"sq", "dq"}
RAW = {"r1", "r2"}
MATE = {"(": ")", "[": "]", "{": "}", "splice": ")", "/*": "*/", "sq": "sq", "dq": "dq"}
START = [("keep", ()), ("take", ()), ("hole", ("{",)), ("quote", ("(",)),
         ("comment", ("/*",)), ("raw", ("r1",)), ("raw", ("r2",))]
FAULTS = ("stall", "earlySync", "flatComment", "shortRaw", "brace", "escape")


class State(NamedTuple):
    mode: str
    stack: tuple
    left: int
    result: str = "run"

    @property
    def top(self):
        return self.stack[-1] if self.stack else "root"

    @property
    def rank(self):
        return 2 * self.left + len(self.stack) + 1 if self.result == "run" else 0


def events(q):
    if q.left == 0:
        return ("END",)
    if q.mode in SYNC:
        return ("(", ")", "[", "]", "{", "}", ";", "NL", "other")
    if q.mode == "quote":
        return ("(", ")", "$(", "$id", "esc(", "esc)", "esc$", "other")
    if q.top in STRINGS:
        return ("sq", "dq", "holeOpen", "}", "escape", "other")
    if q.top == "/*":
        return ("/*", "*/", "other")
    if q.top in RAW:
        return ("q0", "q1", "q2", "q3", "other")
    return ("sq", "dq", "r1", "r2", "{", "}", "/*", "other")


def step(q, c, fault):
    mode, stack, left, _ = q
    if c == "END":
        if mode in SYNC and stack:
            return State(mode, stack[:-1], 0)
        return State(mode, stack, 0, "end" if mode in SYNC else "truncated")
    if mode in SYNC and c in (";", "NL") and (not stack or fault == "earlySync"):
        return State(mode, stack, left - int(mode == "take" or c == "NL"), "sync")
    top = q.top
    if top in RAW:
        need = 1 if fault == "shortRaw" else int(top[1])
        if c.startswith("q") and int(c[1]) >= need:
            stack = stack[:-1]
    elif (c == MATE.get(top) or (fault == "escape" and c == "esc)")
          or (fault == "brace" and c == "}" and top in STRINGS)):
        stack = stack[:-1]
    elif c in ("$(", "holeOpen"):
        stack += ("splice" if c == "$(" else "{",)
    elif top not in STRINGS and (c in MATE or c in RAW):
        if not (fault == "flatComment" and top == c == "/*"):
            stack += (c,)
    if fault != "stall" or c != "other":
        left -= 1
    return State(mode, stack, left, "closed" if not stack and mode not in SYNC else "run")


def valid(q, c, new):
    """Derive the expected stack by context, independently of the unified step."""
    if new.rank >= q.rank or new.left < 0:
        return False
    mode, s, n, _ = q
    if c == "END":
        if mode not in SYNC:
            return new == State(mode, s, 0, "truncated") and bool(s)
        return new == State(mode, s[:-1], 0, "run" if s else "end")
    if mode in SYNC:
        if not s and c in ("NL", ";"):
            return new == State(mode, (), n - int(c == "NL" or mode == "take"), "sync")
        if c in "([{":
            s += (c,)
        elif s and (q.top, c) in (("(", ")"), ("[", "]"), ("{", "}")):
            s = s[:-1]
    elif mode == "quote":
        if c == ")":
            s = s[:-1]
        elif c in ("(", "$("):
            s += ("(" if c == "(" else "splice",)
    elif q.top in RAW:
        if c in ("q2", "q3") or (c == "q1" and q.top == "r1"):
            s = s[:-1]
    elif q.top == "/*":
        if c == "*/":
            s = s[:-1]
        elif c == "/*":
            s += (c,)
    elif q.top in STRINGS:
        if c == q.top:
            s = s[:-1]
        elif c == "holeOpen":
            s += ("{",)
    elif c == "}":
        s = s[:-1]
    elif c != "other":
        s += (c,)
    result = "run" if s or mode in SYNC else "closed"
    return new == State(mode, s, n - 1, result)


def bfs(limit, fault="none"):
    queue = deque((State(mode, stack, limit), ()) for mode, stack in START)
    seen = {q for q, _ in queue}
    terminal = set()
    while queue:
        q, path = queue.popleft()
        if q.result != "run":
            terminal.add((q.mode, q.result))
            continue
        for event in events(q):
            new = step(q, event, fault)
            if not valid(q, event, new):
                if fault == "none":
                    raise AssertionError((q, event, new))
                print(f"[NEG] BFS {fault} caught in {q.mode} on {path + (event,)}")
                return
            if new not in seen:
                seen.add(new)
                queue.append((new, path + (event,)))
    if fault != "none":
        raise AssertionError(f"BFS missed {fault}")
    for mode, _ in START:
        for result in (("sync", "end") if mode in SYNC else ("closed", "truncated")):
            if (mode, result) not in terminal:
                raise AssertionError(f"missing {mode} {result} path")
    print(f"[PASS] BFS {len(seen)} states, bound {limit}, strict progress and all outcomes")
    return len(seen)
