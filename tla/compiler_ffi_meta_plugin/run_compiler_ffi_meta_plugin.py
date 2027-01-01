#!/usr/bin/env python3
"""Source checks, explicit BFS, TLC (when installed) and SMT. No compiler invocation."""
import sys
sys.dont_write_bytecode = True

from collections import Counter, deque
from itertools import product
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import time

HERE = Path(__file__).resolve().parent
CASES = ("normal", "duplicate registration", "wrong CHIR hook", "invalid root", "Unit input")
APIS = ("", "host", "sdk", "chir", "ffi")
TYPES = "Unit Int32 UInt32 OptRef Bytes Nested Nothing Bad".split()
ACCEPT = dict(Java={"Int32", "OptRef"}, ObjC={"Int32", "OptRef", "UInt32"},
              ArkTS={"Int32", "OptRef", "UInt32", "Unit", "Bytes"},
              WasmJS={"Int32", "OptRef", "UInt32", "Bytes", "Nested"})


def initial():
    # Per token (status, accepted registrations, loaded). Closed states retain
    # the entry outcome for the invariant, even after removal from active.
    yield ("host", ("new", 0, False), ("new", 0, False))
    for mask, stage in product(range(16), range(6)):
        yield ("sdk", mask, stage, 0, 0, (), "open", 16)
    for order in ("fxp", "pxf"):
        yield ("chir", order, "", 0, 0, (), "open")
    for backend, ty, out in product(ACCEPT, TYPES, (False, True)):
        yield ("ffi", backend, ty, out, "pending", "none")


def successors(state, fault):
    api, *args = state
    if api == "host":
        for i, (status, n, loaded) in enumerate(args):
            changes = []
            if status == "new":
                changes.append(("active", 0, False))
            if status == "active":
                if not n or fault == 1:
                    changes.append((status, n+1, False))
                changes.extend([("success", n, n == 1), ("failure", n, False)])
            for token in changes:
                pair = args.copy()
                pair[i] = token
                yield (api, *pair)
    elif api == "sdk":
        mask, k, reg, built, calls, result, desc = args
        if result != "open":
            return
        if reg < 3:
            built |= mask & (1, 2, 12)[reg]
            reg += 1
        elif k == 0:
            result, desc = "describe", built
        elif k == 5:
            result = "error"
        else:
            target = 4 if k == 3 and fault == 2 else k
            if built & (1 << (target-1)) and len(calls) < 2:
                calls += ((target, len(calls)+1),)
            else:
                result = "plan"
        yield (api, mask, k, reg, built, calls, result, desc)
    elif api == "chir":
        order, queue, pos, fn, trace, status = args
        if status != "open":
            return
        if len(queue) < 3:
            queue += order[len(queue)]
        elif pos == len(queue):
            status = "ok"
        else:
            kind = queue[pos]
            body = ("valid", "absent", "invalid", "valid")[fn]
            if kind == "p" or kind == "f" and (body == "valid" or fault == 3 and body == "invalid"):
                yield (*state[:-1], "failed")
                trace += (4 if kind == "p" else fn,)
            if kind == "f" and fn < 3:
                fn += 1
            else:
                pos, fn = pos+1, 0
        yield (api, order, queue, pos, fn, trace, status)
    else:
        b, ty, out, phase, rep = args
        if phase == "pending":
            allowed = {"Unit": out or b == "ArkTS" or fault == 4, "Int32": True,
                       "UInt32": b != "Java", "OptRef": True, "Bytes": b in ("ArkTS", "WasmJS"),
                       "Nested": b == "WasmJS", "Nothing": out and b == "ArkTS", "Bad": False}
            yield (*state[:4], "checked" if allowed[ty] else "reject", "none")
        if phase == "checked":
            ref = dict(Java="jobject", ObjC="retained", ArkTS="nullable", WasmJS="descriptor")
            rep = {"Unit": "undefined" if b == "ArkTS" else "void", "Nothing": "throw", "OptRef": ref[b], "Nested": "descriptor",
                   "Bytes": "copy" if b == "ArkTS" else "descriptor"}.get(ty, "number" if b == "ArkTS" else "word")
            yield (*state[:4], "sent", rep)


def safe(state):
    api, *args = state
    if api == "host":
        return all(n <= 1 and (status != "new" or not n) and
                   loaded == (status == "success" and n == 1) for status, n, loaded in args)
    if api == "sdk":
        m, k, reg, built, calls, result, desc = args
        wanted = ((k, 1), (k, 2)) if k in range(1, 5) and m & (1 << (k-1)) else ()
        terminal = {0: "describe", 5: "error"}.get(k, "plan")
        return (built == m % (1, 2, 4, 16)[reg] and calls == wanted[:len(calls)] and
                (reg == 3 or not calls and result == "open") and
                desc == (m if result == "describe" else 16) and
                (result == "open" or result == terminal and calls == wanted))
    if api == "chir":
        order, queue, pos, fn, trace, status = args
        events = {"p": (4,), "f": (0, 3), "x": ()}
        done = sum((events[k] for k in order[:pos]), ())
        if fn:
            done += (0,)
        return (order.startswith(queue) and trace == done and
                (status != "ok" or pos == 3) and (status != "failed" or len(trace) < 3))
    b, t, out, phase, rep = args
    allowed = t in ACCEPT[b] or out and (t == "Unit" or b == "ArkTS" and t == "Nothing")
    if phase == "pending":
        return rep == "none"
    if allowed != (phase != "reject"):
        return False
    if phase != "sent":
        return rep == "none"
    # A backend-first reference table independent of the type-first lowering.
    abi = {
        "Java": ("void", "word", None, "jobject", None, None, None),
        "ObjC": ("void", "word", "word", "retained", None, None, None),
        "ArkTS": ("undefined", "number", "number", "nullable", "copy", None, "throw"),
        "WasmJS": ("void", "word", "word", "descriptor", "descriptor", "descriptor", None),
    }
    return rep == abi[b][TYPES.index(t)]


def bfs(fault):
    # Stuttering (including rejected registration) adds no reachable state.
    todo = deque(initial())
    depth = dict.fromkeys(todo, 1)
    terminal = Counter()
    while todo:
        state = todo.popleft()
        if not safe(state):
            if not fault or state[0] != APIS[fault]:
                raise AssertionError(f"unexpected BFS violation {state}")
            return depth[state]
        children = list(successors(state, fault))
        if not children:
            terminal[state[0]] += 1
        for nxt in children:
            if nxt not in depth:
                depth[nxt] = depth[state]+1
                todo.append(nxt)
    if fault or terminal != dict(host=16, sdk=96, chir=8, ffi=64):
        raise AssertionError(f"BFS coverage failure {fault=} {terminal=}")
    print(f"[PASS] BFS {len(depth)} states, depth {max(depth.values())}, terminals {dict(terminal)}")
    return len(depth)


def tlc(counts):
    tools = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = os.environ.get("JAVA") or shutil.which("java") or (str(tools / "jre/bin/java") if (tools / "jre/bin/java").exists() else None)
    jar_candidates = [os.environ.get("TLA2TOOLS_JAR"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar", "/opt/tla2tools.jar", str(tools / "tla2tools.jar")]
    jar = next((Path(j) for j in jar_candidates if j and Path(j).is_file()), None)
    if not java or not jar:
        print("[SKIP] TLC unavailable (need Java and TLA2TOOLS_JAR)")
        return
    cfg = (HERE/"FfiMetaPlugin.cfg").read_text()
    for fault, expected in enumerate(counts):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            shutil.copyfile(HERE/"FfiMetaPlugin.tla", Path(tmp)/"FfiMetaPlugin.tla")
            (Path(tmp)/"FfiMetaPlugin.cfg").write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
            env = dict(os.environ, TMPDIR=tmp, HOME=tmp)
            args = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx256m",
                    "-Djava.io.tmpdir="+tmp, "-Duser.home="+tmp, "-cp", str(jar),
                    "tlc2.TLC", "-workers", "1", "-fp", "0", "-config", "FfiMetaPlugin.cfg", "FfiMetaPlugin"]
            p = subprocess.run(args, cwd=tmp, env=env, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=120)
            log = p.stdout
            if fault:
                ok = (p.returncode == 12 and "Invariant Safety is violated" in log and
                      f'api |-> "{APIS[fault]}"' in log and len(re.findall(r"^State \d+:", log, re.M)) == expected)
            else:
                ok = (not p.returncode and "No error has been found" in log and
                      f", {expected} distinct states found, 0 states left on queue" in log)
            if not ok:
                raise AssertionError(f"TLC/BFS mismatch for {CASES[fault]}\n{log[-3200:]}")
    print(f"[PASS] TLC matches BFS on {counts[0]} states and all four counterexample depths")


def main():
    import check_ffi_meta_plugin_smt as smt
    start = time.monotonic()
    root = smt.options()
    sources = smt.read_sources(root)
    counts = [bfs(i) for i in range(len(CASES))]
    print("[PASS] BFS caught " + ", ".join(f"{c} at depth {n}" for c, n in zip(CASES[1:], counts[1:])))
    tlc(counts)
    smt.verify(sources)
    print(f"[PASS] suite completed in {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
