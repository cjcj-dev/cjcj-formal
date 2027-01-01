#!/usr/bin/env python3
"""Check anchors, compare the complete TLC and Python graphs, and run SMT.

Run with Python 3 and z3-solver >= 4.13.3. The pinned TLC distribution
provides its own Java. Pass --stdlib DIR or set STDLIB_ROOT to select a
checkout. All run files are temporary children of the suite directory.

Soundness excludes implementation edges absent from the reference, and
completeness excludes missing reference edges. Source anchors check the
translation against selected code patterns. These are manually translated
models, with no compiler, ABI or general OS verification. Concrete source
findings are diagnostic. Missing anchors, unexpected model outcomes and
solver unknowns are fatal.
"""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
import os
import posixpath
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
DEFAULT = "repos/cjcj-std"
PIN = "46d54b403971e542b4b195b7a75364a9ee703507"
MODULE = "SpecStdlibNetIoFs"
TOOLS = Path(os.getenv("TLC_HOME", ".tools/tla"))


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def anchors(root):
    manifest = json.loads((HERE / "anchors.json").read_text())
    require(manifest["repo"] == "stdlib", "unexpected anchor repository")
    sources = {}
    symbols = patterns = 0
    for entry in manifest["anchors"]:
        path = entry["file"]
        require(entry["model"] == MODULE + ".tla" and entry["symbols"], path)
        source = (root / path).read_text(encoding="utf-8")
        # Remove comments without changing source line numbers.
        code = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: "\n"*m[0].count("\n"),
                      source, flags=re.S)
        sources[path] = code
        for name in entry["symbols"]:
            require(re.search(r"\b" + re.escape(name) + r"\b", code),
                    f"{path}: missing exact symbol {name}")
            symbols += 1
        for pattern in entry.get("patterns", []):
            require(re.search(pattern, code, re.M), f"{path}: source drift at /{pattern}/")
            patterns += 1
    require({p.split("/")[3] for p in sources} == {"net", "io", "fs", "process"},
            "missing domain in anchors.json")
    print(f"[anchors] {len(sources)} files, {symbols} exact symbols, {patterns} patterns")
    return sources


def findings(sources):
    # Emit only when the relevant control flow is still present. A changed
    # checkout can fix a finding without needing to patch the reference model.
    base = "stdlib/libs/std/process/"
    path = base + "process.cj"
    proc = sources[path]
    sub = sources[base + "sub_process.cj"]
    streams = sources[base + "process_stream.cj"]
    wait = sub.split("private func subProcessWait(", 1)[1].split("\n}", 1)[0]
    reap = sub.rsplit("func reapSubProcessAfterTimeout(", 1)[1].split("\n}", 1)[0]
    orphan = ("getWaitExitCode(" in wait and "process.closeStdStream()" in wait
              and wait.index("getWaitExitCode(") < wait.index("process.closeStdStream()")
              and "finally" not in wait and "throw TimeoutException()" in sub
              and "pollSubProcessExit(process)" in reap and "close" not in reap
              and "~init()" not in streams)
    if orphan:
        for func in ("run", "executeImpl"):
            body = re.search(r"\bfunc " + func + r"\(.*?\n[ \t]*\}(?=\s*(?:@|private|public|\Z))",
                             proc, re.S)
            if not body or "closeStdStream" in body[0] or "finally" in body[0]:
                continue
            call = re.search(r"reapSubProcessAfterTimeout\(subProcess\)\s+throw e", body[0])
            if call and "subProcess.wait(timeout: timeout)" in body[0]:
                line = proc.count("\n", 0, body.start()+call.start())+1
                print(f"[FIND-UNSOUND] {path}:{line} Unix {func} with stdOut=Pipe: "
                      "timeout reaps the child then discards the only owner without "
                      "closing the parent's read FD (mask 2).")


    # Output completion depends on all writers reaching EOF. The API keeps
    # the only SubProcess reference local until waitOutput returns.
    capture = proc.split("private func executeWithOutputImpl(", 1)[-1].split("\n}", 1)[0]
    output = sub.split("private func subProcessWaitOutput(", 1)[-1].split("\n}", 1)[0]
    first_join = "outStreamFuture.get()"
    if ("stdIn: stdIn" in capture and "subProcess.waitOutput()" in capture
            and "close" not in capture and "readToByteBuffer(process._stdOut)" in output
            and first_join in output and "process.closeStdStream()" in output
            and "close" not in output.split(first_join)[0]
            and output.index(first_join) < output.index("getWaitExitCode(")
            < output.index("process.closeStdStream()")):
        line = sub.count("\n", 0, sub.index(first_join))+1
        print(f"[FIND-UNSOUND] {base}sub_process.cj:{line} Unix executeWithOutput "
              "with stdIn=Pipe and stdOut=Pipe can hang: a child waiting for stdin "
              "EOF keeps stdout open, while the parent joins stdout before closing stdin.")


# Independent declarative BFS. Does not parse the module, read the TLC
# graph, or call Z3. Byte prefixes, logical cursors and bit sets are the
# primary representations, mapped to the observable TLA tuple at each edge.
PATHS = ("", ".. a . b ..", "rel ..", "a abs", "cycle", "missing",
         "rel abs", "abs abs rel", "a b a b", "a rel .. ..", "abs rel")
NAMES = (".", "a", "b", "..", "rel", "abs", "cycle", "missing")


def initial():
    for managed in range(2):
        for a, b in product(range(4), repeat=2):
            yield ("W", a, b, 0, 0, "ready", managed, 0)
        for size in range(1, 4):
            yield ("R", size, 0, 0, 0, "ready", managed, 0)
    for kind in "IO":
        yield (kind, 0, 0, 0, 0, "open")
    for rooted in (0, 1):
        yield "L", rooted, (), ()
    for idx, path in enumerate(PATHS, 1):
        yield ("F", idx, tuple(map(NAMES.index, path.split())), (), 0, "walk")
    for mask in range(8):
        yield ("P", "pipes", mask, mask, 0, -1, 0)


def network(state):
    k, a, b, i, j, phase, managed, pins = state
    total = i+j
    data = "a"*a + "b"*b
    require(data[:total] == "a"*i + "b"*j and total <= len(data), state)
    require((phase == "call" and managed) == bool(pins), state)

    def at(p, advance=0):
        prefix = data[:total+advance]
        borrowed = len(set(data[total:])) if p == "call" and managed else 0
        return k, a, b, prefix.count("a"), prefix.count("b"), p, managed, borrowed

    if phase == "ready":
        yield at("call" if data[total:] else "ok")
    elif phase == "call":
        yield at("wait")
        yield at("error")  # fatal or zero-progress write
        if k == "R":
            yield at("ok")  # EOF
        for n in range(1, len(data[total:total+2])+1):
            yield at("ok" if k == "R" else "ready", n)
    elif phase == "wait":
        yield at("ready")
        yield at("error")
    else:
        require(k != "W" or phase != "ok" or total == len(data), state)
        yield state


def buffered(state):
    kind, physical, buf, logical, cur, op = state
    require(0 <= logical <= 4 and 0 <= physical <= 4, state)
    for goal, origin in product(range(5), ("current", "absolute")):
        yield kind, goal, 0, goal, 0, origin
    if kind == "I":
        pending = tuple(range(logical, physical))
        require(len(pending) == max(buf, 0) and cur+len(pending) <= 2, state)
        yield kind, physical, buf, logical, cur, "position"
        for n in range(1, len(pending)+1):
            yield kind, physical, len(pending[n:]), logical+n, cur+n, "read"
        if buf == 0:
            if logical == 4:
                yield kind, 4, -1, 4, cur, "eof"
            for end in range(logical+1, min(4, logical+2)+1):
                yield kind, end, end-logical, logical, 0, "fill"
                yield kind, end, 0, end, cur, "direct"
    else:
        require(physical+buf == logical and 0 <= buf <= 2, state)
        for event in ("flush", "position"):
            yield kind, logical, 0, logical, 0, event
        for end in range(logical+1, 5):
            # Whole buffers bypass staging, a one-byte tail may be retained.
            begin = end if end-logical >= 2 else (physical if buf < 2 else logical)
            yield kind, begin, end-begin, end, 0, "write"


def lexical(state):
    _, root, raw, _ = state
    if len(raw) == 3:
        yield state
        return
    for token in range(4):
        path = raw + (token,)
        text = "/"*root + "/".join(NAMES[v] for v in path)
        parts = posixpath.normpath(text).strip("/").split("/")
        stack = tuple(NAMES.index(v) for v in parts if v not in ("", "."))
        yield "L", root, path, stack


def filesystem(state):
    _, idx, todo, stack, hops, phase = state
    require(0 <= hops <= 2 and len(stack) <= 3 and set(stack) <= {1, 2}, state)
    if phase != "walk":
        yield state
        return
    work = deque(NAMES[v] for v in todo)
    dirs = list(stack)
    if not work:
        phase = "ok"
    else:
        item = work.popleft()
        if item in ("rel", "abs", "cycle"):
            if hops == 2:
                phase = "loop"
            else:
                hops += 1
                if item == "abs":
                    dirs.clear()
                target = {"rel": ["a", "b"], "abs": ["b"], "cycle": ["cycle"]}[item]
                work.extendleft(reversed(target))
        elif item == "missing":
            phase = "missing"
        elif item == "..":
            dirs = dirs[:-1]
        elif item != ".":
            if len(dirs) == 3:
                phase = "long"
            else:
                dirs.append(NAMES.index(item))
    tail = tuple(map(NAMES.index, work)) if phase == "walk" else ()
    yield "F", idx, tail, tuple(dirs), hops, phase


def process(state):
    _, stage, owner, child, status, cache, reaps = state
    require(reaps in (0, 1) and cache == (abs(status) if reaps else -1), state)
    if stage == "pipes":
        yield "P", "failed", 0, 0, 0, -1, 0
        yield "P", "run", owner, owner, 0, -1, 0
    elif stage in ("run", "timeout"):
        yield "P", "timeout", owner, child, 0, -1, 0
        yield "P", "waitError", 0, child, 0, -1, 0
        yield "P", "abandoned", 0, 0, -9, 9, 1
        for result in (0, 7, 255, -9):
            yield "P", "exit", owner, 0, result, -1, 0
    elif stage == "waitError":
        require(owner == 0 and reaps == 0, state)
        yield state
    elif stage == "exit":
        yield "P", "reaped", owner, 0, status, abs(status), 1
    elif stage == "reaped" and owner:
        yield "P", stage, owner & (owner-1), 0, status, cache, reaps
    elif stage in ("returned", "reaped"):
        require(owner == child == 0, state)
        yield "P", ("cached" if stage == "returned" else "returned"), 0, 0, status, cache, reaps
    else:
        require(owner == child == 0, state)
        yield state


def bfs():
    machine = dict(W=network, R=network, I=buffered, O=buffered, L=lexical, F=filesystem, P=process)
    roots = set(initial())
    pending = deque(roots)
    seen = set(roots)
    edges = set()
    while pending:
        s = pending.popleft()
        following = set(machine[s[0]](s))
        require(following, f"dead end {s}")
        for t in following:
            edges.add((s, t))
            if t not in seen:
                seen.add(t)
                pending.append(t)
    counts = Counter(s[0] for s in seen)
    require(set(counts) == set(machine), "missing BFS machine")
    require({s[-1] for s in seen if s[0] == "F"} ==
            {"walk", "ok", "missing", "loop", "long"}, "incomplete path coverage")
    print("[BFS] " + ", ".join(f"{k}={counts[k]}" for k in sorted(counts)))
    return roots, seen, edges


def freeze(value):
    return tuple(map(freeze, value)) if isinstance(value, list) else value


def read_dot(path):
    states, starts, arcs = {}, set(), set()
    for line in path.read_text().splitlines():
        node = re.match(r'(-?\d+) \[label="x = (<<.*?>>)",', line)
        if node:
            value = node[2].replace(r'\"', '"').replace("<<", "[").replace(">>", "]")
            states[node[1]] = freeze(json.loads(value))
            if "style = filled" in line:
                starts.add(node[1])
        else:
            arc = re.match(r"(-?\d+) -> (-?\d+)", line)
            if arc:
                arcs.add(arc.groups())
    return ({states[i] for i in starts}, set(states.values()),
            {(states[a], states[b]) for a, b in arcs})


def compare(actual, expected):
    for category, got, want in zip(("initial states", "states", "edges"), actual, expected):
        for direction, extra in (("Soundness", got-want), ("Completeness", want-got)):
            if extra:
                raise RuntimeError(f"{direction} mismatch in {category}: {next(iter(extra))}")
    print(f"[TLC ↔ BFS] Soundness + Completeness: identical {len(actual[0])} roots, "
          f"{len(actual[1])} states and {len(actual[2])} edges")


# Each mutant must fail the intended invariant. A parse error, missing
# dependency or timeout can never count as a successful negative control.
MUTANTS = {
    1: ("Soundness", "writev double credit"),
    2: ("Completeness", "reject short sends"),
    3: ("Soundness", "ignore unread"),
    4: ("Safety", "unbounded symlink"),
    5: ("Soundness", "timeout drops pipe owner"),
    6: ("Soundness", "discard cached exit"),
    7: ("Soundness", "skip flush"),
    8: ("Soundness", "drop relative parent"),
}


def tlc(work, fault):
    folder = work / str(fault)
    folder.mkdir()
    cfg = (HERE / (MODULE+".cfg")).read_text()
    require("Fault = 0" in cfg, "expected nominal configuration")
    (folder / (MODULE+".cfg")).write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
    (folder / (MODULE+".tla")).write_bytes((HERE / (MODULE+".tla")).read_bytes())
    java = os.environ.get("JAVA") or (str(TOOLS / "jre/bin/java") if (TOOLS / "jre/bin/java").is_file() else shutil.which("java"))
    jar = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TOOLS / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    require(bool(java) and bool(jar), "TLC requires java and tla2tools.jar")
    cmd = [str(java), "-XX:-UsePerfData", "-XX:+UseParallelGC",
           "-XX:ActiveProcessorCount=2", "-Xmx192m", f"-Djava.io.tmpdir={folder}",
           f"-Duser.home={folder}", "-cp", str(jar), "tlc2.TLC",
           "-noGenerateSpecTE", "-workers", "1", "-metadir", "states"]
    if not fault:
        cmd += ["-dump", "dot", "graph.dot"]
    result = subprocess.run(cmd + [MODULE], cwd=folder, capture_output=True,
                            text=True, timeout=120, env=dict(os.environ, TMPDIR=str(folder)))
    log = result.stdout+result.stderr
    if fault:
        invariant, name = MUTANTS[fault]
        require(result.returncode == 12 and f"Invariant {invariant} is violated" in log,
                f"{name} did not trigger {invariant}\n{log}")
        return
    require(result.returncode == 0 and "No error has been found" in log, log)
    graph = read_dot(folder / "graph.dot")
    total = re.search(r"(\d+) states generated, (\d+) distinct states found", log)
    require(total and int(total[2]) == len(graph[1]) and
            int(total[1]) == len(graph[0])+len(graph[2]), "incomplete TLC graph dump")
    return graph


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.environ.get("STDLIB_ROOT") or DEFAULT,
                        help="checkout containing stdlib/libs/std (default STDLIB_ROOT or %(default)s)")
    root = parser.parse_args().stdlib.resolve()
    require(root.is_dir(), f"missing stdlib root {root}")
    if (root / ".git").exists():
        head = subprocess.check_output(["git", "--no-optional-locks", "-C", str(root),
                                        "rev-parse", "HEAD"], text=True).strip()
        print(f"[source] {root} HEAD {head}" + ("" if head == PIN else f" (target {PIN})"))
    else:
        print(f"[source] {root} (unversioned tree)")
    sources = anchors(root)
    expected = bfs()
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".verify-") as tmp:
        work = Path(tmp)
        with ThreadPoolExecutor(max_workers=3) as pool:
            runs = {f: pool.submit(tlc, work, f) for f in (0, *MUTANTS)}
            subprocess.run([sys.executable, "-B", str(HERE / "check_spec_stdlib_net_io_fs_smt.py")],
                           cwd=HERE, env=dict(os.environ, TMPDIR=tmp), check=True, timeout=120)
            compare(runs[0].result(), expected)
            for f in MUTANTS:
                runs[f].result()
    print(f"[TLC] {len(MUTANTS)} negative controls rejected by expected invariants")
    findings(sources)
    print(f"[PASS] bounded models and conditional proofs in {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(line_buffering=True)
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"[FAIL] {exc}")
