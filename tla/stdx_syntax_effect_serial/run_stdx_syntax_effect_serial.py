#!/usr/bin/env python3
"""Check source anchors, explore independent finite models and run Z3 and TLC."""
import argparse
from collections import deque
from dataclasses import dataclass, replace
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
MODEL = "StdxEffectSerial"
DEFAULT = "repos/cjcj-stdx"


def require(condition, why):
    if not condition:
        raise RuntimeError(why)


def sources(root):
    manifest = json.loads((HERE / "anchors.json").read_text())
    texts = {}
    for row in manifest["anchors"]:
        require(row["repo"] == "cangjie-stdx" and row["model"] == MODEL + ".tla", row)
        path = row["file"]
        text = (root / path).read_text(encoding="utf-8")
        texts[path] = text
        for symbol in row["symbols"]:
            require(re.search(r"\b" + re.escape(symbol) + r"\b", text), f"{path} missing {symbol}")
        for pat in row.get("patterns", ()):
            require(re.search(pat, text), f"{path} no longer matches {pat}")
    require(len(texts) >= 20, "incomplete source manifest")
    print(f"[PASS] {len(texts)} source files under {root}")
    return texts


def explore(label, initial, step, invariant, mutations):
    """Breadth-first closure, stopping a mutant only at an actual invariant failure."""
    def search(fault):
        todo = deque(initial)
        previous = dict.fromkeys(todo)
        while todo:
            state = todo.popleft()
            if not invariant(state):
                path = []
                while previous[state] is not None:
                    state, act = previous[state]
                    path.append(act)
                trace = " -> ".join(reversed(path))
                require(fault, f"{label} violated from {state} via {trace}")
                print(f"[NEG] {label}/{fault} rejected via {trace}")
                return None
            for action, nxt in step(state, fault):
                if nxt not in previous:
                    previous[nxt] = state, action
                    todo.append(nxt)
        require(not fault, f"{label}/{fault} escaped detection")
        require(previous, f"{label} empty initial set")
        return len(previous)
    count = search(None)
    print(f"[BFS] {label} {count} distinct states")
    for mutation in mutations:
        search(mutation)
    return count


ATOMS = ("null", "bool", "int", "float", "string")


def serial():
    initial = [(obj, values, (), ()) for obj in (False, True) for n in range(3)
               for values in product(ATOMS, repeat=n)]

    def step(state, fault):
        obj, values, wire, out = state
        if len(wire) < len(values):
            i = len(wire)
            pair = (i, ATOMS.index(values[i]))
            yield "put" if obj else "add", (obj, values, (pair,) + wire if obj else wire + (pair,), out)
        elif len(out) < len(wire):
            k, tag = wire[len(out)]
            if fault == "wrong-tag":
                tag = (tag + 1) % len(ATOMS)
            if obj and fault == "drop-name":
                k = 0
            yield "fromJson", (obj, values, wire, out + ((k, ATOMS[tag]),))

    def invariant(state):
        obj, values, wire, out = state
        return (len(out) <= len(wire) <= len(values) and len(dict(out)) == len(out)
                and all(0 <= k < len(values) and values[k] == v and (obj or k == j)
                        for j, (k, v) in enumerate(out)))

    return explore("DataModel", initial, step, invariant, ["wrong-tag", "drop-name"])


CASES = ((1, 2, 3, 1), (2, 2, 3, 3), (3, 3, 3, 3))
RESULTS = ("Result", "Exc", "Err")


@dataclass(frozen=True)
class Effect:
    pc: str = "start"
    depth: int = 0
    active: int = 0
    cmd: int = 0
    pos: int = 0
    uses: int = 0
    rejected: bool = False
    outcome: str = "none"
    log: tuple = ()


def effect_step(s, fault):
    if s.pc == "start":
        if s.depth < len(CASES):
            yield "push", replace(s, depth=s.depth+1, active=s.active+1)
        for c in range(1, 5):
            yield f"perf({c})", replace(s, cmd=c, pos=4*s.depth, pc="search")
    elif s.pc == "search":
        f, index = divmod(s.pos-1, 4)
        if not s.pos:
            yield "defaultImpl", replace(s, pc="unwind", outcome="default")
        elif CASES[f][index] == s.cmd:
            yield "tryHandle", replace(s, pc="handler", active=f + (fault == "self-visible"))
        else:
            yield "miss", replace(s, pos=s.pos-1)
    elif s.pc == "handler":
        for outcome in RESULTS:
            yield outcome, replace(s, pc="used", uses=s.uses+1, outcome=outcome)
        yield "discard", replace(s, pc="restore", outcome="exit")
    elif s.pc == "used":
        yield "return", replace(s, pc="restore")
        yield "retry", replace(s, pc="restore", rejected=True, uses=s.uses+(fault == "reuse"))
    elif s.pc == "restore":
        yield "restore", replace(s, pc="unwind", active=s.active if fault == "leak" else s.depth)
    elif s.pc == "unwind" and s.active:
        yield "pop", replace(s, active=s.active-1, pc="finally")
    elif s.pc == "finally":
        k = 1 if fault == "FIFO" else s.active+1
        yield "finalizer", replace(s, log=s.log+(k,), pc="unwind")


def effect_ok(s):
    # Independent oracle: enumerate matching registrations in forward order.
    last = max((4*f+i+1 for f in range(s.depth) for i, c in enumerate(CASES[f])
                if c == s.cmd), default=0)
    masked = s.pc in ("handler", "used", "restore")
    return (0 <= s.uses <= 1 and (not s.rejected or s.uses == 1)
            and (s.uses == 1) == (s.outcome in RESULTS)
            and 0 <= s.active <= s.depth
            and (s.pc != "search" or last <= s.pos)
            and (s.outcome != "default" or last == 0)
            and (not masked or (last == s.pos > 0 and s.active == (last-1)//4))
            and (masked or s.active + len(s.log) + (s.pc == "finally") == s.depth)
            and s.log == tuple(range(s.depth, s.depth-len(s.log), -1)))


@dataclass(frozen=True)
class Pool:
    cap: int
    req: tuple
    queue: tuple
    keys: frozenset
    pc: tuple = ("get", "get")


def pool_step(s, fault):
    for t, (pc, k) in enumerate(zip(s.pc, s.req)):
        q, keys = s.queue, s.keys
        if pc == "get":
            nxt = "put"
            if k in keys:
                q = (k,) + tuple(x for x in q if x != k)
                nxt = "done"
        elif pc == "put":
            if fault != "duplicate":
                q = tuple(x for x in q if x != k)
            keys, q, nxt = keys | {k}, (k,) + q, "size"
        elif pc == "size":
            nxt = "release" if len(keys) > s.cap and fault != "no-spool" else "done"
        elif pc == "release":
            keys, q, nxt = keys.difference(q[-2:]), q[:-2], "done"
        else:
            continue
        stages = list(s.pc)
        stages[t] = nxt
        yield f"{t}.{pc}({k})", Pool(s.cap, s.req, q, keys, tuple(stages))


def pool_ok(s):
    pending = sum(pc in ("size", "release") for pc in s.pc)
    return (frozenset(s.queue) == s.keys and len(s.queue) == len(s.keys)
            and len(s.keys) <= s.cap + pending)


def pool():
    states = []
    for cap in (1, 2):
        q = tuple(range(1, cap+1))
        for req in product(range(1, 5), repeat=2):
            states.append(Pool(cap, req, q, frozenset(q)))
    return explore("LRU", states, pool_step, pool_ok, ["duplicate", "no-spool"])


N = 6


def fuzz_step(s, fault):
    pc, off, rem, peek, used, writes = s
    if pc == "read":
        for n, w in product(range(-1, 8), (1, 2, 4, 8)):
            if 0 <= n <= rem//w + (fault == "exhaustion"):
                yield f"read({n}x{w})", (pc, off+n*w, rem-n*w, 0, 0, frozenset())
        for n in range(3):
            yield f"peek({n})", ("fix", off, rem, min(3*n, rem), 0, frozenset())
    else:
        for w in range(1, 5):
            if used+w <= peek:
                end = used + w + (fault == "inclusive-write")
                yield f"fix({w})", (pc, off, rem, peek, used+w, writes.union(range(used, end)))
            else:
                yield "commit", ("read", off+used, rem-used, 0, 0, frozenset())


def fuzz_ok(s):
    _, off, rem, peek, used, writes = s
    return (0 <= off <= N and off+rem == N and 0 <= used <= peek <= rem
            and all(0 <= i < peek for i in writes))


def bfs():
    e = explore("effects", [Effect()], effect_step, effect_ok, ["reuse", "self-visible", "leak", "FIFO"])
    f = explore("fuzz", [("read", 0, N, 0, 0, frozenset())], fuzz_step, fuzz_ok,
                ["exhaustion", "inclusive-write"])
    return serial() + e + pool() + f


def findings(texts):
    """Replay counterexamples independently of the passing safety properties."""
    def report(file, statement, description):
        path = "src/stdx/" + file
        lines = [i for i, line in enumerate(texts[path].splitlines(), 1) if (line == statement if statement.startswith(" ") else statement in line)]
        if not lines:
            print(f"[FIXED] {path} {description}")
            return
        require(len(lines) == 1, f"source drift: {path} {statement!r} matches {lines}")
        print(f"[FIND] {path}:{lines[0]} {description}")

    fields = [("x", 1), ("x", 2)]
    before = next(value for k, value in fields if k == "x")
    after = dict(fields)["x"]
    if before != after:
        report("encoding/json/to_json.cj", "jo.put(fie.getName(), value)",
               "Exposed duplicate fields x=1,x=2 change get(x) from 1 to 2 on JSON round trip.")
    # Option<Option<Int64>>: Some delegates to inner serialize. Null
    # triggers the outer None branch before inner deserialize can run.
    def encode_option(v):
        return None if v is None else encode_option(v[0]) if isinstance(v, tuple) else v

    if encode_option((None,)) == encode_option(None):
        report("serialization/serialization/serializable.cj", "case Some(x) => x.serialize()",
               "Some(None) and None both encode as DataModelNull and decode as outer None.")

    def replay(s, schedule):
        for t in schedule:
            s = next(nxt for act, nxt in pool_step(s, None) if act.startswith(str(t)+"."))
        return s

    base = "string_intern/base_double_linked_list_memory_cache.cj"
    initial = Pool(2, (3, 4), (1, 2), frozenset({1, 2}))
    sampled = replay(initial, (0, 1, 0, 1, 0, 1))
    if len(sampled.keys) == 4:
        report(base, "let size = getSize()",
               "Size read outside the put lock. Two outstanding puts expose 4 entries at capacity 2.")
    raced = replay(sampled, (0, 1))
    serial_sizes = [len(replay(initial, (a,)*4+(b,)*3).keys) for a, b in [(0, 1), (1, 0)]]
    if not raced.keys and serial_sizes == [2, 2]:
        report(base, "release(chunkSize)",
               "Both callers sample size 4 and release two without rechecking. Cache ends empty, serial orders retain 2.")
    one = Pool(1, (2, 1), (1,), frozenset({1}))
    if not replay(one, (0,)*4).keys:
        report("string_intern/intern_string_pool.cj", "spoolChunkSize: 2",
               "At capacity 1 the second distinct insert evicts both keys, including the new one.")
    # Distinct backing storage, equal content. Two gets precede either put.
    miss = replay(Pool(2, (1, 1), (), frozenset()), (0, 1))
    if miss.pc == ("put", "put") and replay(miss, (0, 1, 0, 1)).keys == {1}:
        for stmt in ("_cache.putObject(value, value)", "_cache.putObject(str, str)"):
            report("string_intern/intern_string_pool.cj", stmt,
                   "Concurrent equal misses return each caller's own storage despite one cache entry.")
        report("string_intern/base_memory_cache.cj", "put(cobj)",
               "Internal putIfAbsent can have two misses, two writes and two None returns for one key.")
    # The separate internal LFU policy resets existing entries to weight 1.
    # Replacing a solitary weight-1 head installs then removes the SAME bucket.
    buckets = {1: "a"}
    old = new = 1
    if buckets[old] == "a" and new in buckets:
        buckets[new] = "a"
        del buckets[old]
    if new not in buckets:
        report("string_intern/lfu_memory_cache.cj", "                countMap.remove(oldCount)",
               "Internal LFU put(a), put(a) deletes the just-reinstalled weight-1 bucket for live a.")

    provider = "fuzz/data_provider.cj"
    # Width classes for ASCII, stray continuations, 2/3/4-byte leads and
    # the native default branch. Only the consumed length is needed here.
    def consumed(raw, maximum):
        limit = min(len(raw), maximum * 3)
        i = 0
        while i < limit:
            lead = raw[i]
            width = 1 if lead < 128 or lead >= 248 else 2 if lead < 224 else 3 if lead < 240 else 4
            if i + width > limit:
                break
            i += width
        return i

    if consumed(b"abc", 1) == 3:
        report(provider, "fixedUtf8[0..consumeCount]",
               "consumeString(1) returns 3 code points on ASCII abc.")
    if consumed("😀".encode(), 1) == 0:
        report(provider, "maxLength * 3) {",
               "A complete four-byte rune stalls repeated consumeString(1) calls at the same offset.")
    limit = ((1 << 63)-1)//3 + 1
    if limit*3 >= 1 << 63:
        report(provider, "maxLength * 3) {",
               f"maxLength={limit} overflows Int64 before clamping, even with one byte left.")
    # Conditional witnesses, without allocating large inputs.
    length = 1 << 31
    if not 0 < length <= (1 << 31)-1:
        for file, stmt in [(provider, "length <= Int64(Int32.Max)"),
                           ("fuzz/callback.cj", "size <= UIntNative(Int32.Max)")]:
            report(file, stmt, "For 2^31 valid bytes, if allocation succeeds, the copy is skipped and zeros are delivered.")


def tlc(count):
    fallback = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = shutil.which("java")
    if not java:
        candidates = [fallback / "jre/bin/java"]
        if "JAVA_HOME" in os.environ:
            candidates.insert(0, Path(os.environ["JAVA_HOME"]) / "bin/java")
        java = next((str(p) for p in candidates if p.is_file()), None)
    jar = os.getenv("TLA2TOOLS_JAR") or os.getenv("TLC_JAR")
    if jar:
        jar = Path(jar).resolve()
        require(jar.is_file(), f"missing configured TLC jar {jar}")
    else:
        jar = next((p for p in (HERE / "tla2tools.jar", fallback / "tla2tools.jar",
                                Path("/usr/share/java/tla2tools.jar")) if p.is_file()), None)
    if java and jar:
        command = [java, "-XX:+UseParallelGC", "-Xmx256m", "-cp", str(jar), "tlc2.TLC"]
    elif shutil.which("tlc"):
        command = [shutil.which("tlc")]
    else:
        print("[SKIP] TLC unavailable. Set TLA2TOOLS_JAR and JAVA_HOME to enable it.")
        return

    original = (HERE / (MODEL+".tla")).read_text()
    # Mutate only private copies. Require an actual invariant violation,
    # so parse errors, tool failures and timeouts never pass as controls.
    tests = [
        ("positive", "", ""),
        ("retry", "!.rejected=TRUE", "!.rejected=TRUE, !.uses=@+1"),
        ("order", "Append(@,s.active+1)", "Append(@,1)"),
        ("tag", "D(pair[2])", '"null"'),
        ("spool", 'THEN "release" ELSE "done"', 'THEN "done" ELSE "done"'),
        ("write", "s.used..(s.used+w-1)", "s.used..(s.used+w)"),
    ]
    for label, old, new in tests:
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            work = Path(tmp)
            require(not old or original.count(old) == 1, f"invalid TLC mutation {label}")
            (work / (MODEL+".tla")).write_text(original.replace(old, new) if old else original)
            shutil.copyfile(HERE / (MODEL+".cfg"), work / (MODEL+".cfg"))
            options = f'-XX:-UsePerfData -Djava.io.tmpdir="{tmp}" -Duser.home="{tmp}"'
            env = dict(os.environ, TMPDIR=tmp, HOME=tmp, JAVA_TOOL_OPTIONS=options)
            result = subprocess.run(command + ["-workers", "1", "-cleanup", MODEL], cwd=work,
                                    env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, timeout=120)
            out = result.stdout
            if old:
                require(result.returncode != 0 and "Invariant Safety is violated" in out, out[-2000:])
                print(f"[NEG] TLC/{label} violated Safety")
            else:
                match = re.search(r"([\d,]+) distinct states found, 0 states left", out)
                require(result.returncode == 0 and "No error has been found" in out and match, out[-2000:])
                actual = int(match[1].replace(",", ""))
                require(count == actual, f"TLC {actual} differs from BFS {count}")
                print(f"[PASS] TLC {actual} distinct states, matches Python BFS")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=os.getenv("STDX_ROOT", DEFAULT),
                        help="stdx checkout (defaults to STDX_ROOT or %(default)s)")
    args = parser.parse_args()
    texts = sources(args.stdx.resolve())
    print("[SCOPE] Finite trees, unique struct keys, object equality by key. JSON text checked separately.")
    print("[SCOPE] Immediate frames plus a one-shot contract. HashMap probing is abstract.")
    count = bfs()
    findings(texts)
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", str(HERE / "check_stdx_effect_serial_smt.py")],
                   check=True, cwd=HERE, env=dict(os.environ, TMPDIR=str(HERE)), timeout=120)
    tlc(count)
    print(f"[PASS] stdx_syntax_effect_serial in {time.monotonic()-start:.2f}s. Findings are non-blocking.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        sys.exit(f"[FAIL] {exc}")
