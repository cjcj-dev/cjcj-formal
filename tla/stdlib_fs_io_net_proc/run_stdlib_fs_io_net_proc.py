#!/usr/bin/env python3
"""Read-only source anchors, exhaustive finite-state checks, Z3 and optional TLC."""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
from algorithm_checks import concrete_checks, require

HERE = Path(__file__).resolve().parent
DEFAULT = "repos/cjcj-std"
BOUND = 4
SPAN = range(BOUND + 1)
CAP = 2
ROOTS = ("relative", "driveRelative", "posix", "drive", "unc", "device")


def sources(root):
    spec = json.loads((HERE / "anchors.json").read_text())
    files = {}
    total = 0
    for anchor in spec["anchors"]:
        rel = anchor["file"]
        require(anchor["repo"] == "cangjie-runtime", rel)
        text = (root / rel).read_text()
        files[rel.removeprefix("stdlib/libs/std/")] = text
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
        for symbol in anchor["symbols"]:
            require(re.search(rf"\b{re.escape(symbol)}\b", code), f"missing {rel} {symbol}")
            total += 1
    print(f"[OK] {root} ({len(files)} files, {total} anchored identifiers)")
    return files


def step_path(state, bad):
    root, stack = state
    for x in (".", "..", "a", "b"):
        q = stack
        if x == "..":
            if stack and stack[-1] != "..":
                q = stack[:-1]
            elif root in ROOTS[:2] or bad:
                q += (x,)
        elif x != ".":
            q += (x,)
        if len(q) <= BOUND:
            yield root, q


def safe_path(state):
    root, stack = state
    first_name = next((i for i, v in enumerate(stack) if v != ".."), len(stack))
    return (len(stack) <= BOUND and (not first_name or root in ROOTS[:2])
            and all(v in ("a", "b") for v in stack[first_name:]))


def step_file(state, bad):
    m, closed, p, end, orig = state
    if closed:
        return
    yield m, True, p, end, orig
    for i in SPAN:
        if m != "Append":
            yield m, False, i, end, orig
        if m in ("Write", "ReadWrite") or bad:
            yield m, False, p, i, orig
    if m in ("Read", "ReadWrite") and p < end:
        yield m, False, p+1, end, orig
    if m != "Read" and p < BOUND:
        yield m, False, p+1, max(end, p+1), orig


def safe_file(state):
    mode, _, p, end, orig = state
    return (p in SPAN and end in SPAN and (mode != "Read" or end == orig)
            and (mode != "Append" or p == end >= orig))


def step_byte(state, bad):
    p, a, cap, eof = state
    for n in SPAN:
        yield n, a+p-n, cap, eof
        grown = cap if n <= cap else max(n, cap+cap//2)
        if grown <= BOUND:
            yield min(p, n), n-min(p, n), grown, n
        if n:
            if a > 0:
                k = min(a, n)
                yield p+k, a if bad else a-k, cap, eof
            grown = cap
            if n > cap-p-max(0, a):
                grown = max((p if a < 0 else cap)+n, cap+cap//2)
            if grown <= BOUND:
                yield p, max(0, a)+n, grown, max(p, eof)+n


def safe_byte(state):
    p, a, cap, eof = state
    return p in SPAN and 0 <= eof <= cap <= BOUND and p+a == eof


def step_input(state, bad):
    f, logical, cur, a = state
    if a == 0:
        yield f, logical, cur, -1
        for n in range(1, BOUND-f+1):
            if n <= CAP:
                yield f+n, logical, 0, n
            yield f+n, logical+n, cur, 0
    for n in range(1, a+1):
        yield f, logical+n, cur+n, a-n
    for target in SPAN:
        yield f + (target-logical) - (0 if bad else max(a, 0)), target, 0, 0


def step_output(state, bad):
    f, logical, cur, _ = state
    for n in range(1, BOUND-logical+1):
        if n < CAP and n <= CAP-cur:
            yield f, logical+n, cur+n, 0
        else:
            flushed = f if bad else f+cur
            yield flushed+(n if n >= CAP else 0), logical+n, n if n < CAP else 0, 0
    for target in SPAN:
        yield f+cur+(target-logical), target, 0, 0


def safe_stream(state, sign):
    f, logical, cur, a = state
    return (f in SPAN and logical in SPAN and 0 <= cur <= CAP and -1 <= a <= CAP-cur
            and logical == (f-max(0, a) if sign < 0 else f+cur))


def step_ip(state, bad):
    width, fields, gap = state
    if len(fields) < width - (gap >= 0 and not bad):
        for x in (0, 1):
            yield width, fields+(x,), gap
    if width == 8 and gap < 0 and len(fields) < width:
        yield width, fields, len(fields)


def safe_ip(state):
    width, words, gap = state
    if gap == -1:
        return len(words) <= width
    expanded = words[:gap]+(0,)*(width-len(words))+words[gap:]
    return (width == 8 and 0 <= gap <= len(words) < width and len(expanded) == width
            and expanded[:gap]+expanded[gap+width-len(words):] == words)


def step_process(state, bad):
    phase, pipes, owned, status, cache, count = state
    if phase == "new":
        for mask in range(8):
            yield "setup", mask, mask, -1, -1, 0
    if phase in ("new", "setup"):
        yield "failed", pipes, 0, -1, -1, 0
    if phase == "setup":
        yield "live", pipes, owned, -1, -1, 0
    if phase == "live":
        yield "timeout", pipes, 0 if bad else owned, -1, -1, 0
    if phase in ("live", "timeout"):
        for code in (0, 1):
            yield "exited", pipes, owned, code, -1, 0
    if phase == "exited":
        yield "reaped", pipes, owned, status, status, count+1
    if phase == "reaped":
        yield "done", pipes, 0, status, cache, count


def safe_process(state):
    phase, pipes, owned, status, cache, count = state
    if phase in ("done", "reaped"):
        if not (count == 1 and cache == status and status in (0, 1)):
            return False
    elif count or cache != -1:
        return False
    return owned == (0 if phase in ("failed", "done") else pipes)


def explore(init, step, safe, mutant):
    pending = deque(init)
    seen = set(init)
    generated = len(init)
    while pending:
        state = pending.popleft()
        if not safe(state):
            return len(seen), generated, state
        generated += 1  # explicit stutter in Next
        for successor in step(state, mutant):
            generated += 1
            if successor not in seen:
                seen.add(successor)
                pending.append(successor)
    return len(seen), generated, None


def bfs():
    files = [(m, False, n if m == "Append" else 0, 0 if m == "Write" else n, n)
             for m in ("Read", "Write", "ReadWrite", "Append") for n in SPAN]
    streams = [(0, 0, 0, 0)]
    models = [
        ("Path", [(r, ()) for r in ROOTS], step_path, safe_path),
        ("File", files, step_file, safe_file),
        ("ByteBuffer", [(0, 0, c, 0) for c in SPAN], step_byte, safe_byte),
        ("Input", streams, step_input, lambda s: safe_stream(s, -1)),
        ("Output", streams, step_output, lambda s: safe_stream(s, 1)),
        ("IP", [(w, (), -1) for w in (4, 8)], step_ip, safe_ip),
        ("Process", [("new", 0, 0, -1, -1, 0)], step_process, safe_process),
    ]
    distinct = generated = 0
    for name, init, step, safe in models:
        count, edges, failure = explore(init, step, safe, False)
        require(failure is None, f"{name} reachable violation {failure}")
        _, _, witness = explore(init, step, safe, True)
        require(witness is not None, f"{name} mutant survived")
        print(f"[BFS] {name} {count} states [NEG] caught mutant at {witness}")
        distinct += count
        generated += edges
    print(f"[BFS] {generated} generated, {distinct} distinct")
    return generated, distinct


def tlc(expected):
    # Use a self-contained scratch directory even for TLC's trace dumps.
    local = Path(os.getenv("TLC_HOME", ".tools/tla"))
    jar = next((p for p in (HERE/"tla2tools.jar", Path("/usr/share/java/tla2tools.jar"),
                            local/"tla2tools.jar") if p.is_file()), None)
    if os.getenv("TLA2TOOLS_JAR"):
        jar = Path(os.environ["TLA2TOOLS_JAR"]).resolve()
        require(jar.is_file(), f"Missing jar {jar}")
    java = shutil.which("java") or str(Path(os.getenv("JAVA_HOME", local/"jre"))/"bin/java")
    if not jar or not Path(java).is_file():
        print("[SKIP] TLC needs Java and TLA2TOOLS_JAR")
        return
    with tempfile.TemporaryDirectory(dir=HERE) as folder:
        tmp = Path(folder)
        for ext in ("tla", "cfg"):
            shutil.copyfile(HERE/f"FsIoNetProc.{ext}", tmp/f"FsIoNetProc.{ext}")
        cmd = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx256m",
               f"-Djava.io.tmpdir={tmp}", f"-Duser.home={tmp}", "-jar", str(jar),
               "-workers", "1", "-config", "FsIoNetProc.cfg", "FsIoNetProc.tla"]

        def run():
            return subprocess.run(cmd, cwd=tmp, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=120,
                                  env=dict(os.environ, HOME=folder, TMPDIR=folder))

        result = run()
        stats = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left",
                          result.stdout)
        require(result.returncode == 0 and stats and "No error has been found" in result.stdout,
                result.stdout)
        actual = tuple(int(n.replace(",", "")) for n in stats.groups())
        require(actual == expected, f"TLC {actual} != Python BFS {expected}")
        print(f"[TLC] {actual[1]} distinct states, generated and distinct counts match BFS")
        spec = tmp/"FsIoNetProc.tla"
        spec.write_text(spec.read_text().replace("d-Unread", "d", 1))
        bad = run()
        require(bad.returncode != 0 and "Invariant Safe is violated" in bad.stdout, bad.stdout)
        print("[NEG] TLC rejected uncompensated Current seek")


def main():
    started = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdlib", type=Path, default=os.getenv("STDLIB_ROOT", DEFAULT),
                        help="checkout root containing stdlib/libs/std")
    args = parser.parse_args()
    files = sources(args.stdlib.resolve())
    concrete_checks(files)
    counts = bfs()
    import check_fs_io_net_proc_smt
    check_fs_io_net_proc_smt.main()
    tlc(counts)
    print(f"[PASS] completed in {time.monotonic()-started:.2f}s, [FIND] is non-blocking")


if __name__ == "__main__":
    main()
