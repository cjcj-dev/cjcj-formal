"""Independent finite reference search. No parsing of TLA or use of Z3."""
from collections import deque
from dataclasses import dataclass, replace
from struct import Struct

CONTROLS = {
    "magic": "RoundtripSoundness", "tag": "RoundtripSoundness",
    "mode": "RoundtripSoundness", "old": "RoundtripCompleteness",
    "hash": "InvalidationSoundness", "miss": "InvalidationCompleteness",
    "early": "CommitSoundness", "drop": "CommitCompleteness",
}
GOOD = {"ok", "older", "patch"}
BAD = {"magic", "major", "future", "absent", "mode", "arity", "short",
       "crMagic", "ref", "tag", "length", "unverified"}
CACHE = {"same", "collision", "changed", "differentOwner", "args", "version",
         "missing", "source", "depSig", "depBody", "invalid", "noCjo", "object"}
# Compact test representation of observable fields, not a FlatBuffers parser.
HEADER = Struct("<I4sBBB?4s?")
MODES = [(0, 0), (1, 2), (2, 0), (0, 1), (1, 2), (2, 0)]
FLAGS = [0, 2, 1, 3, 0, 2]  # bit 0 const, bit 1 inline


def expected(i):
    return (i % 2, 7, i, 5-i, "interface" if i % 2 else "extend", (i+1) % 6,
            5-i, MODES[i], (i+2) % 3, FLAGS[i], i+10 if FLAGS[i] else 0,
            "branch" if i % 2 else "add", (i % 2, 1), 5-i)


def send(i, f):
    header = HEADER.pack(7 if f == "short" else 128,
                         b"CJXX" if f == "magic" else b"CJOF",
                         1 if f == "major" else 2,
                         {"older": 2, "future": 4}.get(f, 3),
                         255 if f == "patch" else 0, f != "absent",
                         b"CR00" if f == "crMagic" else b"CR01", f != "unverified")
    slots = [i % 3, (i+1) % 3] if i else []
    slots = {"mode": [3, 0], "arity": [1]}.get(f, slots)
    flags = (2 if i % 2 else 0) + int(i in (2, 3))
    op, tag = ((25, 4), (2, 5))[i % 2]
    return header + bytes([1-i % 2, 7, i+1, 6-i, 2 if i % 2 else 10, (i+1) % 6+1,
                           6-i, (i+2) % 3, flags, i+11 if flags else 0,
                           op, 1 if f == "tag" else tag, 1 if f == "length" else 2,
                           0 if f == "ref" else i % 2+1, 2, 6-i, *slots])


def receive(data, mutant):
    size, ident, major, minor, _, present, abi, valid = HEADER.unpack_from(data)
    if not valid or size < 12 or not present or abi != b"CR01":
        return None
    if (ident != b"CJOF" and mutant != "magic") or major != 2 or minor > 3:
        return None
    if mutant == "old" and minor < 3:
        return None
    slot, key, param, bound, kind, parent, member, ret, flags, body, op, tag, n, a, b, ty, *m = data[HEADER.size:]
    if len(m) not in (0, 2) or max([ret, *m]) > 2:
        return None
    if n != 2 or not (1 <= a <= n and 1 <= b <= n):
        return None
    if mutant != "tag" and {2: 5, 25: 4}.get(op) != tag:
        return None
    modes = tuple(m) if m and mutant != "mode" else (0, 0)
    return ((1, 0)[slot], key, param-1, bound-1, {10: "extend", 2: "interface"}[kind],
            parent-1, member-1, modes, ret, flags, body-1 if body and flags else 0,
            {2: "branch", 25: "add"}[op], (a-1, b-1), ty-1)


@dataclass(frozen=True)
class State:
    pc: str
    case: str
    i: int = 0
    wire: bytes = b""
    loaded: tuple = ()
    final: int = 1
    artifacts: int = 1
    pending: int = 0
    temp: int = 0
    backend: bool = False


ACTIVE = ("invalidate", "codegen", "stage", "build", "copy", "rename")
DONE = {"aborted", "crashed", "committed", "hit", "accepted", "rejected"}


def successors(s, mutant):
    if s.pc == "encode":
        yield replace(s, pc="decode", wire=send(s.i, s.case))
    elif s.pc == "decode":
        row = receive(s.wire, mutant)
        yield replace(s, pc="accepted" if row else "rejected", loaded=row or ())
    elif s.pc == "lookup":
        # A different semantic key may share both the path and the module hash.
        old_hash = 1
        new_hash = old_hash | ((s.case == "changed") << 63)
        hash_match = old_hash == new_hash
        identity = s.case != "differentOwner" and (mutant == "hash" or s.case != "collision")
        clean = s.case not in {"source", "depSig", "depBody", "args", "version"}
        complete = s.final and s.case not in {"invalid", "noCjo", "object"}
        hit = hash_match and identity and clean and complete and mutant != "miss"
        yield replace(s, pc="hit" if hit else "invalidate")
    elif s.pc in ACTIVE:
        yield replace(s, pc="crashed")
        yield replace(s, pc="aborted", pending=0, temp=0)
        changes = (dict(final=0), dict(artifacts=2),
                   dict(pending=2, final=2 if mutant == "early" else s.final),
                   dict(backend=True), dict(temp=s.pending),
                   dict(final=0 if mutant == "drop" else s.temp, pending=0, temp=0))
        step = ACTIVE.index(s.pc)
        yield replace(s, pc=(ACTIVE + ("committed",))[step+1], **changes[step])
    elif s.pc in DONE:
        yield s
    else:
        raise ValueError(s)


def violation(s):
    if s.pc == "accepted" and (s.case not in GOOD or s.loaded != expected(s.i)):
        return "RoundtripSoundness"
    if s.pc == "rejected" and s.case in GOOD:
        return "RoundtripCompleteness"
    if s.pc == "hit" and (s.case != "same" or s.final != s.artifacts):
        return "InvalidationSoundness"
    if s.case == "same" and s.pc not in {"lookup", "hit"}:
        return "InvalidationCompleteness"
    if ((s.final and s.final != s.artifacts) or
            (s.final == 2 and (s.pc != "committed" or not s.backend)) or
            (s.pc in {"aborted", "committed"} and (s.pending or s.temp)) or
            (s.temp and (not s.backend or s.pending != s.temp))):
        return "CommitSoundness"
    if s.pc == "committed" and s.final != 2:
        return "CommitCompleteness"


def explore(mutant="none"):
    roots = [State("encode", f, i) for f in sorted(GOOD | BAD) for i in range(6)]
    roots += [State("lookup", q, final=int(q != "missing")) for q in sorted(CACHE)]
    queue = deque((s, (s.pc,)) for s in roots)
    seen = set(roots)
    generated = len(roots)
    depth = 0
    while queue:
        s, path = queue.popleft()
        depth = max(depth, len(path))
        problem = violation(s)
        if problem:
            if problem != CONTROLS.get(mutant):
                raise AssertionError((problem, path, s))
            return f"{problem} ({s.case}, profile {s.i}, {' -> '.join(path)})"
        for child in successors(s, mutant):
            generated += 1
            if child not in seen:
                seen.add(child)
                queue.append((child, path + (child.pc,)))
    if mutant != "none":
        raise AssertionError(f"surviving BFS mutation {mutant}")
    if not DONE.issubset({s.pc for s in seen}):
        raise AssertionError("missing outcome")
    for q in CACHE - {"same"}:
        if not any(s.case == q and s.pc == "committed" for s in seen):
            raise AssertionError(f"no successful rebuild for {q}")
    return generated, len(seen), depth


if __name__ == "__main__":
    print("BFS generated, distinct, depth", explore())
    for name in CONTROLS:
        print(name, explore(name))
