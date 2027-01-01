"""Independent transition system, plus exact comparison with a TLC DOT dump."""

import os
import re
import shutil
import subprocess
import tempfile
from collections import deque
from itertools import product
from pathlib import Path

from stdx_source import HERE, capture, require

MODEL = "SpecStdxActorsSyntaxLog"
TLC = Path(os.getenv("TLC_HOME", ".tools/tla"))
ACTOR = (0, 0, 0)


def project(state):
    phase, jobs = state
    # The BFS carries only per-ticket states. Project to the TLC queue record.
    q = tuple(i for i, v in enumerate(jobs, 1) if v == 0)
    running = tuple(i for i, v in enumerate(jobs, 1) if v == -1)
    published = tuple(v for v in jobs if v > 0)
    return ACTOR, len(jobs), q, running, published, phase, tuple(max(0, v) for v in jobs)


def successors(state, limit, capacity, mutant):
    phase, jobs = state
    if phase == 2:
        yield state
        return
    if phase == 0:
        if len(jobs) < limit and jobs.count(0) < capacity:
            yield 0, jobs + (0,)
        if mutant != "ignore cancellation":
            yield 1, jobs
    elif all(x > 0 for x in jobs) or mutant == "drop pending":
        yield 2, jobs
    for i, status in enumerate(jobs):
        if status == -1:
            for outcome in (1, 2, 3):
                yield phase, jobs[:i] + (outcome,) + jobs[i + 1 :]
        if status == 0 and (
            all(x > 0 for x in jobs[:i])
            or (mutant == "overlap" and -1 in jobs)
            or (mutant == "reorder" and -1 not in jobs)
        ):
            yield phase, jobs[:i] + (-1,) + jobs[i + 1 :]


def bfs(limit, capacity, mutant=None):
    start = (0, ())
    todo = deque([start])
    seen = {start}
    edges = set()
    while todo:
        s = todo.popleft()
        phase, jobs = s
        _, n, q, workers, done, _, _ = project(s)
        if len(workers) > 1:
            return "mutex"
        if jobs != done + (-1,) * len(workers) + (0,) * len(q):
            return "FIFO"
        if phase == 2 and len(done) != n:
            return "drain"
        targets = list(successors(s, limit, capacity, mutant))
        if phase == 0 and (1, jobs) not in targets:
            return "missing cancel"
        require(targets and len(q) <= capacity and n <= limit, f"deadlock or overflow {s}")
        for t in targets:
            require(all(v <= 0 or v == t[1][i] for i, v in enumerate(jobs)), "future overwritten")
            if phase == 1 and t[0] == 1:

                def rank(x):
                    return 2 * x.count(0) + x.count(-1)

                require(rank(t[1]) < rank(jobs), "nondecreasing drain")
            edges.add((project(s), project(t)))
            if t not in seen:
                todo.append(t)
                seen.add(t)
    return {project(s) for s in seen}, edges


def expected_graph(config):
    limit, capacity = [int(capture(r"\b" + key + r"\s*=\s*(\d+)", config)) for key in ["N", "Capacity"]]
    nodes, edges = bfs(limit, capacity)
    for mutation, failure in [
        ("overlap", "mutex"),
        ("reorder", "FIFO"),
        ("drop pending", "drain"),
        ("ignore cancellation", "missing cancel"),
    ]:
        require(bfs(limit, capacity, mutation) == failure, f"BFS missed {mutation}")
    print(f"[BFS] {len(nodes)} actor states, {len(edges)} edges, 4 controls detected")
    grids = [
        (range(6), range(6)),
        (range(6), range(7)),
        (range(1, 4), range(2, 8)),
        (range(8), range(6)),
        (range(256), range(2)),
        (range(2), range(2)),
        (range(8), range(2)),
        (range(65), range(3)),
        (range(16), range(16)),
        (range(4), range(4)),
        (range(12), range(12)),
    ]
    for k, grid in enumerate(grids, 1):
        for x, y in product(*grid):
            s = ((k, x, y), 0, (), (), (), 0, ())
            nodes.add(s)
            edges.add((s, s))
    return nodes, edges


def read_dot(path):
    ids = {}
    edges = []
    node = re.compile(
        r'(-?\d+) \[label=".*?test = <<([\d, ]+)>>.*?n \|-> (\d+), '
        r"q \|-> <<([\d, ]*)>>, busy \|-> \{([\d, ]*)\}, "
        r"done \|-> <<([\d, ]*)>>, phase \|-> (\d+), results \|-> <<([\d, ]*)>>\]"
    )

    def ints(s):
        return tuple(map(int, re.findall(r"\d+", s)))

    for line in path.read_text().splitlines():
        line = line.replace(r"\n  ", " ").replace(">> ]", ">>]")
        if m := node.match(line):
            key, test, n, q, busy, done, phase, results = m.groups()
            ids[key] = (ints(test), int(n), ints(q), ints(busy), ints(done), int(phase), ints(results))
        elif m := re.match(r"(-?\d+) -> (-?\d+)", line):
            edges.append(m.groups())
    return set(ids.values()), {(ids[a], ids[b]) for a, b in edges}


def check_graph():
    cfg = (HERE / f"{MODEL}.cfg").read_text()
    nodes, edges = expected_graph(cfg)
    for mutant, expected in enumerate(
        [None, "Soundness", "Completeness", "Future", "Soundness", "Completeness"]
    ):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            work = Path(tmp)
            shutil.copyfile(HERE / f"{MODEL}.tla", work / f"{MODEL}.tla")
            (work / f"{MODEL}.cfg").write_text(cfg.replace("Mutant = 0", f"Mutant = {mutant}"))
            java = os.environ.get("JAVA") or (str(TLC / "jre/bin/java") if (TLC / "jre/bin/java").is_file() else shutil.which("java"))
            jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TLC / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
            require(bool(java) and bool(jar), "TLC requires java and tla2tools.jar")
            cmd = [
                str(java),
                "-XX:-UsePerfData",
                "-XX:+UseParallelGC",
                "-Xmx384m",
                f"-Djava.io.tmpdir={tmp}",
                f"-Duser.home={tmp}",
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-workers",
                "1",
                "-noGenerateSpecTE",
                "-metadir",
                str(work / "states"),
            ]
            if not mutant:
                cmd.extend(["-dump", "dot", "graph.dot"])
            proc = subprocess.run(
                cmd + [MODEL],
                cwd=work,
                check=False,
                env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=120,
            )
            out = proc.stdout
            if expected:
                require(proc.returncode != 0 and f"Invariant {expected} is violated" in out, out[-2400:])
                print(f"[TLC] negative control {mutant} violated {expected} as expected")
            else:
                require(
                    proc.returncode == 0
                    and "No error has been found" in out
                    and "Finished checking temporal properties" in out,
                    out[-2400:],
                )
                actual, steps = read_dot(work / "graph.dot")
                for label, got, wanted in [("states", actual, nodes), ("edges", steps, edges)]:
                    require(
                        got == wanted, f"TLC/BFS {label} differ, example {next(iter(got ^ wanted), None)}"
                    )
                print(
                    f"[TLC] Soundness + Completeness + Drain passed. Exact graph match "
                    f"({len(nodes)} states, {len(edges)} edges)"
                )
