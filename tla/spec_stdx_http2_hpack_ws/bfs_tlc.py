"""Independent trace enumeration and exact comparison with the exported TLC graph."""

from ast import literal_eval
from collections import Counter, deque
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
SPEC = "SpecStdxHttp2Ws"
START = (0, 0, (3, 3, 3), (68, ()), (0, 0), 0, 0, 0, (0, 0))


def transitions(tag, state):
    if tag == 1:
        # Sets of endpoints still permitted to send. A reservation allows
        # only its owner to send the first HEADERS.
        live = {3: {0, 1}, 4: {1}, 5: {0}, 6: set()}
        for side in range(2):
            k = side * 10
            if state == 0:
                yield k + 1, 1 + side
                ends = live[3]
            elif state in (1, 2):
                ends = {state - 1}
            else:
                ends = live[state]
            if 1 <= state <= 5:
                yield k + 6, 6
            if side in ends:
                for op in range(2, 6 if state >= 3 else 4):
                    after = ends - {side} if op & 1 else ends
                    yield k + op, next(s for s in live if live[s] == after)
    elif tag == 2:
        if not state:
            yield 1, 0
        for sid in (1, 3):
            if state in (0, sid):
                k = 10 * sid + 2 * bool(state)
                yield k, sid
                yield k + 1, 0
    elif tag == 3:
        conn, stream, base = state
        for n in range(4):
            if not n or min(conn, stream) >= n:
                yield n, (conn - n, stream - n, base)
            if n and conn <= 3 - n:
                yield 10 + n, (conn + n, stream, base)
            if n and stream <= 3 - n:
                yield 20 + n, (conn, stream + n, base)
            if stream - base <= 3 - n:
                yield 30 + n, (conn, stream - base + n, n)
    elif tag == 4:
        cap, entries = state
        for event in (33, 34, 103, 200, 233, 234, 266, 267, 268, 302):
            limit, queue = (cap, entries + (event,)) if event < 200 else (event - 200, entries)
            total = 0
            keep = ()
            for size in reversed(queue):
                total += size
                if total > limit:
                    break
                keep = (size,) + keep
            yield event, (limit, keep)
    elif tag == 5:
        value, weight = state
        if weight < 0:
            yield 256, (0, 0)
        elif not weight:
            for n in range(32):
                yield n, (n, 1 if n == 31 else -1)
        else:
            for n in (0, 1, 127):
                yield n, (value + (n << (7 if weight > 1 else 0)), -1)
                if weight == 1:
                    yield n + 128, (31 + n, 128)
    elif tag == 6:
        for width in (5, 6, 30):
            yield width, (state + width) & 7
        yield 100 + (-state & 7), 0
    elif tag == 7 and state != 3:
        for opcode in (0,) if state else (1, 2):
            yield opcode * 10, state or opcode
            yield opcode * 10 + 1, 0
        for op in (8, 9, 10):
            for cls, length in enumerate((0, 1, 125, 126, 2)):
                if length <= 125 and (op != 8 or cls not in (1, 4)):
                    yield op * 100 + 10 + cls, 3 if op == 8 else state
    elif tag == 8:
        # DFA rows, columns = token, equal, DQUOTE, other octet, end.
        rows = ("1----", "12---", "44340", "3353-", "44-40", "----0")
        for i, ch in enumerate(rows[state], 1):
            if ch != "-":
                yield i, int(ch)
    elif tag == 9:
        n, space = state
        if n < 70:
            for t in (0, 1):
                yield t + 1, (n + 1, t)
        if n and not space:
            yield 3, (0, 0)


def bfs():
    roots = {(i, s, -1) for i, s in enumerate(START, 1)}
    queue, seen, edges = deque(roots), set(roots), set()
    while queue:
        src = queue.popleft()
        i, s, label = src
        if label == -1:
            out = [(i, dest, event) for event, dest in transitions(i, s)]
        else:
            out = [(i, s, -1)]
        for dest in out or [src]:
            edges.add((src, dest))
            if dest not in seen:
                seen.add(dest)
                queue.append(dest)
    return roots, seen, edges


def freeze(x):
    return tuple(map(freeze, x)) if isinstance(x, list) else x


def graph(dot):
    names, initial = {}, set()
    for key, raw, suffix in re.findall(r'^(-?\d+) \[label="node = ([^"]+)"(.*)$', dot, re.M):
        names[key] = freeze(literal_eval(raw.replace("<<", "[").replace(">>", "]")))
        if "filled" in suffix:
            initial.add(names[key])
    edges = {(names[a], names[b]) for a, b in re.findall(r"^(-?\d+) -> (-?\d+)", dot, re.M)}
    return initial, set(names.values()), edges


def compare(expected, actual):
    for name, ref, got in zip(("initial", "reachable", "edge"), expected, actual):
        for kind, diff in (("Soundness", got - ref), ("Completeness", ref - got)):
            if diff:
                raise ValueError(f"BFS {kind} {name}: {next(iter(diff))}")


def verify():
    ref = bfs()
    print(
        "[BFS] decision states by projection",
        dict(sorted(Counter(i for i, _, e in ref[1] if e == -1).items())),
    )
    for fault, violation in enumerate((None, "Soundness", "Completeness")):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            d = Path(folder)
            shutil.copyfile(HERE / (SPEC + ".tla"), d / (SPEC + ".tla"))
            cfg = (HERE / (SPEC + ".cfg")).read_text()
            (d / (SPEC + ".cfg")).write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
            java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").is_file() else shutil.which("java"))
            jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TLC / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
            if not java or not jar:
                raise RuntimeError("TLC requires java and tla2tools.jar")
            cmd = [
                str(java),
                "-XX:-UsePerfData",
                "-XX:+UseParallelGC",
                "-Xmx384m",
                f"-Djava.io.tmpdir={d}",
                f"-Duser.home={d}",
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-workers",
                "1",
                "-seed",
                "42",
                "-fp",
                "0",
                "-metadir",
                str(d / "states"),
            ]
            if not fault:
                cmd += ["-dump", "dot", "graph.dot"]
            run = subprocess.run(
                cmd + [SPEC],
                cwd=d,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=120,
            )
            if fault:
                if not run.returncode or f"Invariant {violation} is violated" not in run.stdout:
                    raise RuntimeError(run.stdout)
                print(f"[TLC negative] fault {fault} violated {violation} as expected")
                continue
            if run.returncode or "Model checking completed. No error" not in run.stdout:
                raise RuntimeError(run.stdout)
            got = graph((d / "graph.dot").read_text())
            compare(ref, got)
            print(
                f"[TLC + BFS] Soundness + Completeness: {len(ref[1])} states,"
                f" {len(ref[2])} edges, exact match"
            )
            for kind, change in (
                ("Soundness", got[2] | {(next(iter(got[0])),) * 2}),
                ("Completeness", got[2] - {next(iter(got[2]))}),
            ):
                try:
                    compare(ref, (*got[:2], change))
                except ValueError as err:
                    if kind not in str(err):
                        raise
                else:
                    raise RuntimeError(f"BFS missed {kind} mutation")
            print("[BFS negative] extra and missing edges detected")


if __name__ == "__main__":
    verify()
