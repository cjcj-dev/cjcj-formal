#!/usr/bin/env python3
"""Run the state searches and arithmetic proofs. Never compile or run runtime code."""

import sys

sys.dont_write_bytecode = True
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter, deque
from itertools import product
from pathlib import Path

import check_rt_api_mem_asm_smt as smt

HERE = Path(__file__).resolve().parent
MODEL = "RtApiMemAsm"
FAULTS = ("baseline", "busy shutdown", "stale CAS", "lost link", "wrong context", "guard floor")
COLD = ("api", "off", 0, frozenset(), False, 0, 0, (0, 0), 0)
EMPTY = ("slab", (), frozenset(), 0, ((), ()), (0, 0), frozenset())
INITIAL = [COLD, ("bump", 4056, (0, 0), ()), ("mn", 0, False, False)]
INITIAL.extend((*EMPTY, tuple(range(32, 4096 - stride + 1, stride))) for stride in (4064, 2032, 1352))


def put(pair, p, v):
    return (v, pair[1]) if p == 1 else (pair[0], v)


def api(s, fault):
    k, phase, n, refs, probe, cpu, tls, bank, reg = s
    if phase == "off":
        yield "claim", (k, "build", 5, *s[3:])
    elif phase == "build":
        yield "rollback", COLD
        yield "publish", (k, "up", 1, *s[3:])
    elif phase == "drain":
        yield "destroy", COLD
    else:
        if probe:
            yield "cancel", (k, phase, n - 1, refs, False, *s[5:])
            if n == 2 or fault == 1:
                yield "claim fini", (k, "drain", 5, refs, False, *s[5:])
        else:
            yield "retain fini", (k, phase, n + 1, refs, True, *s[5:])
        for p in (1, 2):
            if p not in refs:
                yield f"retain{p}", (k, phase, n + 1, refs | {p}, probe, cpu, tls, put(bank, p, p), reg)
            elif cpu == p:
                yield f"return{p}", (*s[:5], 0, 0, put(bank, p, reg), 0)
            else:
                yield f"release{p}", (k, phase, n - 1, refs - {p}, probe, cpu, tls, put(bank, p, 0), reg)
                if not cpu:
                    yield f"dispatch{p}", (*s[:5], p, p, bank, bank[2 - p if fault == 4 else p - 1])


def bump(s, fault):
    _, cur, reads, log = s
    for p, (size, align) in enumerate(((8, 8), (12, 16)), 1):
        old = reads[p - 1]
        if not old:
            yield f"read{p}", ("bump", cur, put(reads, p, cur), log)
            continue
        start = (old + align - 1) & -align
        end = start + size
        clear = put(reads, p, 0)
        if end <= 4096 and (cur == old or fault == 2):
            yield f"commit{p}", ("bump", end, clear, log + ((start, end, align),))
        else:
            yield f"reject{p}", ("bump", cur, clear, log)


def slab(s, fault):
    _, partial, full, n, chains, counts, live, slots = s
    for p in partial[:1] or sorted({1, 2} - full):
        q = chains[p - 1] or slots
        left = len(q) - 1
        yield (
            f"alloc{p}",
            (
                "slab",
                (partial or (p,)) if left else partial[1:],
                full if left else full | {p},
                n + (not partial),
                put(chains, p, q[1:]),
                put(counts, p, left),
                live | {(p, q[0])},
                slots,
            ),
        )
    for p, x in sorted(live):
        q = (x,) + chains[p - 1]
        release = counts[p - 1] + 1 == len(slots)
        ls = tuple(i for i in partial if i != p) if release else ((p,) + partial if p in full else partial)
        yield (
            f"free{p}.{x}",
            (
                "slab",
                ls,
                full - {p},
                n - release,
                put(chains, p, () if release or fault == 3 else q),
                put(counts, p, 0 if release else len(q)),
                live - {(p, x)},
                slots,
            ),
        )


def mn(s, fault):
    for value, grow, guard in product(
        (0, 1, 16, 127, 128, 8192, 1048576, 1048577), (False, True), (False, True)
    ):
        kb = value if 1 <= value <= 1048576 else (16 if grow else 8192)
        if guard and fault != 5:
            kb = max(kb, 128)
        yield f"config({value},{grow},{guard})", ("mn", kb, guard, True)


def safe(s):
    if s[0] == "mn":
        _, kb, guard, ready = s
        return not ready or (128 if guard else 1) <= kb <= 1048576
    if s[0] == "api":
        _, phase, n, refs, probe, cpu, tls, bank, reg = s
        if phase != "up":
            return n == (0 if phase == "off" else 5) and s[3:] == COLD[3:]
        return (
            n == 1 + len(refs) + probe
            and cpu == reg == tls
            and cpu in refs | {0}
            and bank == tuple(p if p in refs else 0 for p in (1, 2))
        )
    if s[0] == "bump":
        _, cur, _, log = s
        prev = 4056
        for lo, hi, a in log:
            if not (prev <= lo < hi <= 4096 and lo % a == 0):
                return False
            prev = hi
        return cur == prev
    _, ls, full, n, chains, counts, live, slots = s
    if n != len(ls) + len(full) or len(set(ls) | full) != n:
        return False
    for p, q in enumerate(chains, 1):
        used = {x for i, x in live if i == p}
        if len(q) != len(set(q)) or len(q) != counts[p - 1] or used.intersection(q):
            return False
        if (p in full) != (len(used) == len(slots)) or (p in ls) != (0 < len(q) < len(slots)):
            return False
        if used.union(q) != (set(slots) if p in full or p in ls else set()):
            return False
    return True


def bfs(fault):
    seen = set(INITIAL)
    queue = deque((s, ()) for s in INITIAL)
    steps = {"api": api, "bump": bump, "slab": slab, "mn": mn}
    while queue:
        s, trace = queue.popleft()
        if not safe(s):
            if not fault:
                raise RuntimeError(f"unsafe {s} via {trace}")
            print(f"[NEG] BFS {FAULTS[fault]} via {' -> '.join(trace)}")
            return
        for action, t in steps[s[0]](s, fault):
            if t not in seen:
                seen.add(t)
                queue.append((t, trace + (action,)))
    if fault:
        raise RuntimeError(f"undetected BFS fault {fault}")
    print("[PASS] BFS", dict(sorted(Counter(s[0] for s in seen).items())), len(seen), "states")
    return len(seen)


def tlc(expected):
    cache = Path("/tmp/npt_tlc_dl")
    java = cache / "jre/bin/java"
    jar = cache / "tla2tools.jar"
    exe = str(java) if java.is_file() else shutil.which("java")
    if not exe or not jar.is_file():
        print("[SKIP] TLC unavailable, checked Python BFS and mutants")
        return
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        work = Path(tmp)
        shutil.copyfile(HERE / (MODEL + ".tla"), work / (MODEL + ".tla"))
        cfg = (HERE / (MODEL + ".cfg")).read_text()
        cmd = [
            exe,
            "-XX:-UsePerfData",
            "-XX:+UseParallelGC",
            "-Xmx256m",
            f"-Djava.io.tmpdir={tmp}",
            f"-Duser.home={tmp}",
            "-cp",
            str(jar),
            "tlc2.TLC",
            "-workers",
            "1",
            "-cleanup",
            "-noGenerateSpecTE",
            MODEL,
        ]
        for i, label in enumerate(FAULTS):
            (work / (MODEL + ".cfg")).write_text(cfg.replace("Fault = 0", f"Fault = {i}"))
            proc = subprocess.run(
                cmd,
                check=False,
                cwd=work,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=120,
                env=dict(os.environ, HOME=tmp, TMPDIR=tmp),
            )
            out = proc.stdout
            if i:
                if proc.returncode == 0 or "Invariant Safety is violated" not in out:
                    raise RuntimeError(f"TLC mutant {label}\n{out}")
                print("[NEG] TLC detected", label)
            else:
                m = re.search(r"(\d+) distinct states found, 0 states left", out)
                if proc.returncode or not m or int(m[1]) != expected or "No error has been found" not in out:
                    raise RuntimeError(f"TLC/BFS mismatch or TLC error\n{out}")
                print(f"[PASS] TLC and BFS agree on {expected} distinct states")


def main():
    start = time.monotonic()
    src = smt.sources()
    expected = bfs(0)
    for i in range(1, len(FAULTS)):
        bfs(i)
    tlc(expected)
    smt.run(src)
    print(f"[PASS] completed in {time.monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
