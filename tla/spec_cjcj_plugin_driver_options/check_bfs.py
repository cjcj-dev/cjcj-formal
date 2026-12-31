"""Executable reference graph. No TLA interpreter, Z3 or TLC state input."""

from collections import deque
from itertools import product
from functools import lru_cache
import re


def glob(pattern, package):
    """Match by recursive suffix consumption, including zero-length **."""
    if not pattern:
        return True
    tokens, parts = pattern.split("."), package.split(".")

    @lru_cache(None)
    def match(i, j):
        if i == len(tokens):
            return j == len(parts)
        if tokens[i] == "**":
            return match(i + 1, j) or (j < len(parts) and match(i, j + 1))
        return j < len(parts) and tokens[i] in ("*", parts[j]) and match(i + 1, j + 1)

    return match(0, 0)


PATTERNS = ("", "a", "a.*", "a.**")
PACKAGES = ("a", "a.b", "a.b.c", "ab")
TARGETS = (
    "bad",
    "x86_64-linux-gnu",
    "arm64-linux-gnu",
    "x86_64-w64-mingw32",
    "aarch64-apple-darwin",
    "aarch64-apple-ios11",
    "wasm32-wasi",
    "wasm32-wasip2",
    "wasm32-unknown-wasip3",
    "wasm32-js",
    "wasm32-unknown-wasip1",
)
MODES = ("exe", "staticlib", "dylib", "cjo", "chir", "obj", "bad")


def initial():
    for args in product(range(6), repeat=3):
        yield (5, *args, 1, 0, 0)
    for mask, mode, p, q in product(range(17), range(5), range(4), range(1, 5)):
        yield (1, mask, mode, p, q, 0, 0, 0, -1, 0, 0)
    for mode, fail in product(range(5), (1, 2, 4, 8)):
        yield (1, 15, mode, 0, 1, fail, 0, 0, -1, 0, 0)
    for persistent in (0, 1):
        yield (2, persistent, 0, 0, 0, 0, 0)
    for t, r, f, o in product(range(1, len(TARGETS) + 1), range(3), range(3), range(len(MODES))):
        yield (3, t, r, f, o, 0, 0, 0, 0, 0)
    for a, b, k, i, v in product(range(3), range(3), (1, 2, 3), (0, 1), (1, 2)):
        yield (4, a, b, k, i, v, 0, a, b, 0)


def resolve(spelling):
    if spelling == "bad":
        return 0, 0
    arch, *rest = spelling.split("-")
    system = rest[-1] if arch == "wasm32" or rest[0] == "apple" else rest[-2]
    return (
        dict(x86_64=1, arm64=2, aarch64=2, wasm32=3)[arch],
        dict(linux=1, w64=2, darwin=3, ios11=4, wasi=5, wasip1=5, wasip2=6, wasip3=7, js=8)[system],
    )


def pipeline(x, mutant):
    _, mask, out, p, q, fail, pc, events, saved, live, error = x
    # Plan the whole trace first. Each instruction is (PC, observable bit).
    if not 0 < mask < 16:
        plan = [(0, 0), (9, 0), (10, 0)]
    else:
        hit = glob(PATTERNS[p], PACKAGES[q - 1]) or mutant == 1
        hooks = mask if hit else 0
        if mutant == 2:
            hooks &= ~2
        late = bool(mask & 12) or out == 2
        plan = [(0, 0), (1, hooks & 1), (2, hooks & 2), (3, 0 if late else 16)]
        if out != 1 or late:
            plan += [
                (4, hooks & 4),
                (5, 0 if out in (2, 3) else hooks & 8),
                (6, 16 if late else 0),
                (7, 32 if out == 0 else 0),
            ]
            if out == 0:
                plan.append((8, 64))
        plan += [(9, 0), (10, 0)]
    if pc == 10:
        return x
    j = next(i for i, (pos, _) in enumerate(plan) if pos == pc)
    nxt, bit = plan[j + 1][0], plan[j][1]
    if pc == 0 and nxt == 9 or fail and bit == fail:
        error, nxt, bit = 1, 9, 0
    if bit == 16:
        saved = events
    if pc == 0:
        live = int(not error)
    if pc in (6, 9):
        live = 0
    return (*x[:6], nxt, events | bit, saved, live, error)


def successors(x, mutant):
    if x[0] == 1:
        yield pipeline(x, mutant)
    elif x[0] == 2:
        _, p, h, count, *_ = x
        if count == 3:
            yield x
            return
        for e in range(1, 5):
            # Replay the full request log, ignoring the stored PID and seq.
            log = 5 * h + e
            ops = []
            while log:
                log, op = divmod(log, 5)
                ops.insert(0, op)
            pid = seq = 0
            children = []
            for op in ops:
                if op != 4 and not pid:
                    children.append(len(children) + 1)
                    pid = children[-1]
                if p and (op == 1 or mutant == 3 and op == 3):
                    seq += 1
                else:
                    pid = seq = 0
            yield (2, p, h * 5 + e, count + 1, pid, seq, len(children))
    elif x[0] == 3:
        _, t, r, f, o, pc, arch, system, _, _ = x
        if pc == 0:
            yield (*x[:5], 1, *resolve(TARGETS[t - 1]), 0, 0)
        elif pc == 1:
            allowed = (range(1, 9), {5, 8}, {7})[f]
            ok = system in allowed and o != 6 and not (r == 2 and system in (6, 7))
            root = 1 if r == 1 else 2 if system in (3, 4) else 0
            yield (*x[:5], 2, arch, system, root, int(ok))
        else:
            yield x
    elif x[0] == 5:
        _, a, b, c, pc, stop, error = x
        if pc == 4:
            yield x
            return
        token = ("a.cj", "--", "--target", "--plugin-arg=p:k=v", "--wasm-threads", "--bad")[x[pc]]
        if not stop:
            if token == "--":
                stop = 1
            elif token == "--bad" or token == "--target" and pc == 3:
                pc, error = 3, 1
            elif token == "--target":
                pc += 1
        yield (5, a, b, c, pc + 1, stop, error)
    else:
        _, a, b, key, imp, value, pc, u, v, wire = x
        meta = {1: a, 2: b}
        if not imp and key in meta:
            meta[key] = value
        if pc == 0:
            yield (*x[:6], 1, *meta.values(), 0)
        elif pc == 1:
            yield (*x[:6], 2, 0, 0, int(f"{u}{v}", 3))
        elif pc == 2:
            yield (*x[:6], 3, meta[1], 0 if mutant == 4 else meta[2], wire)
        else:
            yield x


def bfs(mutant=0):
    queue = deque(initial())
    states = set(queue)
    generated = len(states)
    while queue:
        for y in successors(queue.popleft(), mutant):
            generated += 1
            if y not in states:
                states.add(y)
                queue.append(y)
    return states, generated


def verify(dump, generated):
    rows = re.findall(r"x\s*=\s*<<([\d,\s-]+)>>", dump)
    tlc = {tuple(map(int, row.split(","))) for row in rows}
    states, count = bfs()
    if tlc != states or count != generated or len(rows) != len(tlc):
        raise AssertionError(
            f"TLC/BFS mismatch {generated}/{count} examples "
            f"{list(tlc - states)[:2]} {list(states - tlc)[:2]}"
        )
    for mutant in range(1, 5):
        wrong, _ = bfs(mutant)
        if not wrong - states or not states - wrong:
            raise AssertionError(f"BFS mutant {mutant} survived")
    print(
        f"[BFS] {len(states)} distinct states equal in both directions, {count} generated, 4 controls detected"
    )
