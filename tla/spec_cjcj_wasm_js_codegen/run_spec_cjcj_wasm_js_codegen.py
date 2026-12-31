#!/usr/bin/env python3
"""Run the entire suite. Keep TLC state, temporary files and caches local."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, deque
from itertools import product
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
MODEL = "SpecWasmJsCodegen"
NO = (-1,)
LIMIT = 64 << 20
SIG = {
    106: ("ii", "i"),
    124: ("ll", "l"),
    146: ("ff", "f"),
    160: ("dd", "d"),
    81: ("ll", "i"),
    167: ("l", "i"),
    173: ("i", "l"),
    40: ("i", "i"),
    55: ("il", ""),
    16: ("li", "i"),
    17: ("lii", "i"),
}
RUNES = (
    -1,
    0,
    36,
    127,
    128,
    2047,
    2048,
    55295,
    55296,
    57343,
    57344,
    65535,
    65536,
    128512,
    1114111,
    1114112,
)


def require(cond, reason):
    if not cond:
        raise RuntimeError(reason)


def seeds():
    bits = range(2)
    domains = [
        (list(SIG) + [26, 27],),
        (range(3), range(3), bits, (1, 2), bits),
        (RUNES,),
        ((4096, 4097, 65528, 65536, LIMIT - 8, LIMIT), (0, 1, 7, 8, 9, 65535, 65536, LIMIT)),
        (range(3), range(3, 7), range(3)),
        (range(1, 13), range(1, 5), (0, 16, 17), bits),
        (range(4), bits, bits, range(6)),
        (
            (0, 2, 2**24, 2**24 + 1),
            (0, 1, 2**28, 2**28 + 1),
            (0, 8, 10, 11, 12, 2**24 + 8, 17 * 2**24 + 8),
        ),
        (bits, bits, bits, bits),
        ((1024, 1118, 65535), (1, 2, 1047458, 1047459), (1, 16, 17)),
        ((1, 3, 5), (0, 1, 3), bits),
    ]
    for k, dims in enumerate(domains, 1):
        for x in product(*dims):
            yield k, x, 0, ()


def oracle(k, x):
    if k == 1:
        op, *stack = x
        if op == 26:
            return tuple(stack[:-1]) if stack else NO
        if op == 27:
            if len(stack) < 3 or stack[-1] != 1 or stack[-2] != stack[-3]:
                return NO
            return tuple(stack[:-2])
        args, res = SIG[op]
        for t in reversed(args):
            if not stack or stack.pop() != "ilfd".index(t) + 1:
                return NO
        return tuple(stack + ["ilfd".index(t) + 1 for t in res])
    if k == 2:
        target, form, event, payload, depth = x
        if (target, form) not in {(0, 0), (0, 1), (1, 0), (2, 0)} or payload != 1 or depth:
            return NO
        return (1, 1) if event else (0, 0)
    if k == 3:
        try:
            return tuple(chr(x[0]).encode("utf-8"))
        except ValueError:
            return NO
    if k == 4:
        base, n = x
        end = base + max(8, (n + 7) & -8)
        return NO if (base & 7 or end > LIMIT) else (base, end, -(-end // 65536))
    if k == 5:
        attr, between, ident = x
        return (1, attr) if attr and between != 5 and ident else NO
    if k == 6:
        ordinal, core, count, func = x
        expected = "ilfd".index("iiiiiiillfdi"[ordinal - 1]) + 1
        return (128 - ordinal, core) if func and core == expected and count <= 16 else NO
    if k == 7:
        argc, sret, owner, total = x
        return (argc, argc) if total == argc + sret + owner else NO
    if k == 9:
        return (2,) if x[::2] == x[1::2] else NO
    if k == 10:
        first, n, pages = x
        return ((first + n - 1) // 65536 + 1,) if first + n <= pages * 65536 else NO
    if k == 11:
        return (5, 1) if x == (5, 1, 1) else NO
    j, b, total = x
    return (4 + j, 8 + j) if j <= 2**24 and b <= 2**28 and total == 8 + j + b else NO


def edges(state):
    k, x, p, y = state
    if not k:
        yield from seeds()
    elif p == 3:
        yield state
    elif k == 5 and p < 2:
        token = x[p]
        pending = token if p == 0 else (0 if token == 5 else y[0])
        yield k, x, p + 1, (pending,)
    else:
        if k == 1 and len(x) <= 3:
            for value in range(1, 5):
                yield k, (*x, value), 0, ()
        yield k, x, 3, oracle(k, x)


def bfs():
    queue = deque([(0, (), 0, ())])
    seen = set(queue)
    while queue:
        for s in edges(queue.popleft()):
            if s not in seen:
                seen.add(s)
                queue.append(s)
    coverage = Counter((k, y != NO) for k, x, p, y in seen if p == 3)
    for k in range(1, 12):
        require(coverage[k, True] and coverage[k, False], f"empty decision class {k}")
    print(
        f"[BFS] {len(seen)} states, {sum(coverage.values())} decisions, accepted and rejected cases in all 11 families"
    )
    return seen


def diff(seen, actual):
    def failures(a, b):
        return {s for s in a - b if s[2] == 3 and s[3] != NO}

    return failures(actual, seen), failures(seen, actual)


def parse_dump(file):
    states = set()
    for row in re.split(r"State \d+:", file.read_text())[1:]:
        data = row.strip().removeprefix("st = ").replace("<<", "[").replace(">>", "]")
        k, x, p, y = json.loads(data)
        states.add((k, tuple(x), p, tuple(y)))
    return states


def check_tlc(seen):
    dist = Path(os.getenv("TLC_HOME", "/tmp/npt_tlc_dl")).resolve()
    java = os.getenv("JAVA") or (str(dist / "jre/bin/java") if (dist / "jre/bin/java").is_file() else shutil.which("java") or "java")
    jar = next((p for p in (os.getenv("TLA2TOOLS_JAR"), str(dist / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    require(bool(jar), "tla2tools.jar not found")
    cfg = (HERE / (MODEL + ".cfg")).read_text()
    for mutant, violation in enumerate(("", "Soundness", "Completeness")):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            wd = Path(tmp)
            shutil.copyfile(HERE / (MODEL + ".tla"), wd / (MODEL + ".tla"))
            (wd / (MODEL + ".cfg")).write_text(cfg.replace("Mutant = 0", f"Mutant = {mutant}"))
            cmd = [
                str(java),
                "-XX:-UsePerfData",
                "-XX:+UseParallelGC",
                "-XX:ActiveProcessorCount=2",
                "-Xmx384m",
                f"-Djava.io.tmpdir={wd}",
                f"-Duser.home={wd}",
                "-cp",
                str(jar),
                "tlc2.TLC",
                "-workers",
                "1",
                "-noGenerateSpecTE",
                "-fp",
                "0",
            ]
            if not mutant:
                cmd += ["-dump", "reachable"]
            proc = subprocess.run(
                cmd + [MODEL],
                check=False,
                cwd=wd,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=120,
            )
            log = proc.stdout
            if mutant:
                witness = 55296 if mutant == 1 else 65536
                require(
                    proc.returncode != 0
                    and f"Invariant {violation} is violated" in log
                    and f"<<3, <<{witness}>>, 3," in log,
                    log,
                )
                print(f"[TLC] negative control {mutant} violated {violation} at U+{witness:04X}")
                continue
            require(proc.returncode == 0 and "No error has been found" in log, log)
            actual = parse_dump(wd / "reachable.dump")
            extra, missing = diff(seen, actual)
            require(
                not extra and not missing and actual == seen,
                f"TLC/BFS mismatch, example {next(iter(actual ^ seen), None)}",
            )
            print(f"[TLC] Soundness + Completeness, {len(actual)} states match BFS exactly")
            # Independently ensure the comparison catches both classes of error.
            for code, bad in ((55296, (237, 160, 128)), (65536, NO)):
                changed = actual - {(3, (code,), 3, oracle(3, (code,)))}
                changed.add((3, (code,), 3, bad))
                require(
                    tuple(map(len, diff(seen, changed))) == ((1, 0) if code == 55296 else (0, 1)),
                    "BFS mutation survived",
                )
            print("[BFS] both state-set mutations detected")


def main():
    start = time.monotonic()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cjcj", type=Path, default=os.getenv("CJCJ_ROOT", "/root/cj_build/wt_010_cjcj"))
    p.add_argument(
        "--native",
        choices=("auto", "on", "off"),
        default="auto",
        help="compile native fixtures if SDK and release archives exist (auto), require (on), or skip (off)",
    )
    args = p.parse_args()
    root = args.cjcj.resolve()
    os.environ.update(TMPDIR=str(HERE), PYTHONDONTWRITEBYTECODE="1")
    import check_spec_wasm_js_codegen_smt as smt
    from source_checks import audit

    print(f"[SOURCE] {root} (reference revision a406e35d)")
    findings = audit(root, args.native)
    check_tlc(bfs())
    smt.main()
    print(f"[PASS] {len(findings)} non-blocking source findings, elapsed {time.monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
