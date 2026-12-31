#!/usr/bin/env python3
"""Run source checks, BFS, Z3, and (when available) TLC without touching stdx."""
import argparse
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
import bfs_actors_tls as bfs
import check_actors_tls_smt as smt

HERE = Path(__file__).resolve().parent


def sources(root):
    data = json.loads((HERE / "anchors.json").read_text())
    assert data["suite"] == "tla/stdx_actors_tls_state"
    files = {}
    count = 0
    for anchor in data["anchors"]:
        assert anchor["repo"] == "stdx" and anchor["symbols"]
        path = root / anchor["file"]
        text = path.read_text()
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
        missing = set(anchor["symbols"]) - set(re.findall(r"\b\w+\b", code))
        if missing:
            raise AssertionError(f"{path} missing {sorted(missing)}")
        files[path.name] = text
        count += len(anchor["symbols"])
    future = files["actor_future.cj"]
    assert re.search(r"this.result = outcome\s+isReady.store\(true\)\s+cond.notifyAll", future)
    assert re.search(r"while \(true\) \{\s+if \(isReady.load\(\)\).*?timeElapsed >= timeout",
                     future, re.S)
    assert "now - entry.created < lifetime && entry.key.matches(key)" in files["context_cache.cj"]
    for bits, block in ((256, 64), (512, 128)):
        assert f"SHA{bits}_BLOCK_SIZE: Int64 = {block}" in files["native.cj"]
    print(f"[PASS] stdx anchors | {len(files)} files, {count} symbols")
    return files


def check_boundaries():
    # Byte lengths rather than character counts. Use an independent strict
    # decoder here, since the TLC model starts from valid protocol names.
    def decode(wire):
        if len(wire) > 65535:
            raise ValueError("list length")
        names = []
        while wire:
            n = wire[0]
            if not n or n >= len(wire):
                raise ValueError("frame length")
            names.append(wire[1:n + 1])
            wire = wire[n + 1:]
        return names

    names = [b"h2", "é".encode(), b"h2", b"x" * 255]
    assert decode(b"".join(map(bfs.frame, names))) == names
    for operation, data in ((decode, b"\0"), (decode, b"\x02a"),
                            (decode, bfs.frame(b"x" * 255) * 256), (bfs.frame, b"x" * 256)):
        try:
            operation(data)
        except ValueError:
            continue
        raise AssertionError("invalid ALPN length accepted by reference codec")

    # DNS inputs only. Mirror hostnameForVerify, then apply the reference
    # SAN policy to ASCII labels. Native IP parsing is outside this model.
    def match(host, pattern):
        labels = (host.rstrip(".") or host).lower().split(".")
        san = pattern.lower().split(".")
        if not all(labels) or len(labels) != len(san):
            return False
        if san[0] == "*" and len(san) > 1:
            san[0] = labels[0]
        return labels == san

    assert match("WWW.Example.org.", "www.example.ORG")
    assert match("a.example.org...", "*.example.org")
    for host in ("example.org", ".example.org", "a.b.example.org", "a.example.net"):
        assert not match(host, "*.example.org")
    assert not match("abc.example.org", "a*.example.org")
    assert not match("abc.example.org", "abc.*.org")
    print("[PASS] ALPN length boundaries and DNS SAN examples")


def check_logging(files):
    # Compare the actual numeric constants against an independent severity order.
    levels = {k: int(v, 0) for k, v in re.findall(
        r'LogLevel\("(\w+)", ([-0-9xA-F_]+)\)', files["log_level.cj"])}
    order = "ALL TRACE DEBUG INFO WARN ERROR FATAL OFF".split()
    assert "this.level <= level" in files["logger.cj"]
    assert re.search(r"if \(this.enabled\(level\)\) \{\s+let record:[^\n]+message\(\)", files["logger.cj"])
    for i, minimum in enumerate(order):
        for j, event in enumerate(order[1:-1], 1):
            assert (levels[minimum] <= levels[event]) == (i <= j)

    # Enumerate well-formed LogValue traces to depth two. Compare the
    # TextLogWriter stack and haveName state to direct recursive formatting.
    def values(depth):
        yield "1"
        if depth:
            yield []
            yield {}
            for v in values(depth - 1):
                yield [v, "1"]
                yield {"x": v, "y": "1"}

    def render(v):
        if isinstance(v, dict):
            return "{" + ",".join(k + ":" + render(x) for k, x in v.items()) + "}"
        if isinstance(v, list):
            return "[" + ",".join(map(render, v)) + "]"
        return v

    def write(record):
        stack = []
        output = []
        have_name = False

        def emit(v):
            nonlocal have_name
            if stack:
                if stack[-1] == "array":
                    output.append(",")
                elif stack[-1] == "empty array":
                    stack[-1] = "array"
                else:
                    assert stack[-1] == "object" and have_name
                    have_name = False
            if isinstance(v, dict):
                stack.append("empty object")
                if len(stack) > 1:
                    output.append("{")
                for k, x in v.items():
                    assert not have_name
                    if stack[-1] == "object":
                        output.append("," if len(stack) > 1 else " ")
                    stack[-1] = "object"
                    output.append(k + (":" if len(stack) > 1 else "="))
                    have_name = True
                    emit(x)
                assert not have_name
                stack.pop()
                if stack:
                    output.append("}")
            elif isinstance(v, list):
                stack.append("empty array")
                output.append("[")
                for x in v:
                    emit(x)
                output.append("]")
                stack.pop()
            else:
                output.append(v)

        emit(record)
        assert not stack and not have_name
        return "".join(output)

    for value in values(2):
        assert write({"a": value, "b": "1"}) == "a=" + render(value) + " b=1"
    print("[PASS] log thresholds and structured text writer traces")


def findings(files):
    def note(file, statement, message):
        text = files[Path(file).name]
        if text.count(statement) == 1:
            line = text.count("\n", 0, text.index(statement)) + 1
            print(f"[FIND] src/stdx/{file}:{line} {message}")

    # Reuse after explicit removal does not depend on duplicate-map-add semantics.
    state = bfs.remove(bfs.put(bfs.EMPTY_STORE, b"a", 1), b"a")
    state = bfs.put(bfs.tick(state), b"a", 2)
    assert state[1][0] == 2
    assert bfs.put(state, b"b", 1)[1][0] == 0
    assert bfs.drain(bfs.tick(state))[1][0] == 0
    session = files["sessions.cj"]
    if re.search(r"func remove\(key: SessionKey\) \{\s*sessions.remove\(key\)\s*(?://[^\n]*\s*)*\}", session):
        note("net/tls/sessions.cj", "sessions.remove(old.key)",
             "After remove and key reuse, FIFO eviction of the old entry drops the replacement.")
        note("net/tls/sessions.cj", "sessions.remove(removed.key)",
             "After remove and key reuse, expiry of the old entry drops the younger replacement.")

    assert bfs.frame(b"") == bytes([0])
    assert len(bfs.frame(b"x" * 255) * 256) == 65536
    helper = files["alpn.cj"].split("func alpnListToByteArray", 1)[1].split("return buf", 1)[0]
    if helper.count("if (") == 1 and "if (ss > 255)" in helper:
        note("net/tls/alpn.cj", "if (ss > 255)",
             "The helper encodes an empty name as a zero-length frame (RFC 7301 §3.1).")
        note("net/tls/alpn.cj", "bufLen = bufLen + 1 + ss",
             "256 names of 255 bytes produce 65536 bytes, exceeding the 16-bit list size.")

    writer = files["text_logger.cj"]
    branch = "case EmptyObject => stack[stack.size - 1] = NoEmptyObject"
    if branch in writer.split("func beforeValue()", 1)[1]:
        site = writer.index(branch, writer.index("func beforeValue()"))
        line = writer.count("\n", 0, site) + 1
        print(f"[FIND] src/stdx/logger/text_logger.cj:{line} "
              "beforeValue accepts a first unnamed object value, e.g. startObject then writeInt.")


def tlc_command():
    java = os.getenv("JAVA") or shutil.which("java")
    jars = [HERE / "tla2tools.jar", HERE.parent / "existing/tla2tools.jar",
            HERE.parents[1] / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"),
            Path("/usr/share/java/tla2tools.jar"), Path("/opt/tla2tools.jar")]
    if os.getenv("TLA2TOOLS_JAR"):
        jars.insert(0, Path(os.environ["TLA2TOOLS_JAR"]))
    for jar in jars:
        if java and jar.is_file():
            return [shutil.which(java) or java, "-Xmx384m", "-XX:+UseParallelGC",
                    "-cp", str(jar.resolve()), "tlc2.TLC"]
    tlc = shutil.which("tlc")
    return [tlc] if tlc else None


MUTANTS = {
    "ActorFutureMailbox": (r"IF 1 \in ready THEN result[1]", r"IF ~expired THEN result[1]", "WaitResult"),
    "TlsSessionAlpn": ("<<Len(p)>>", "<<Len(p)-1>>", "Framing"),
}


def tlc_check(command, model, states, mutant):
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        work = Path(temp)
        text = (HERE / f"{model}.tla").read_text()
        old, new, invariant = MUTANTS[model]
        if mutant:
            assert text.count(old) == 1
            text = text.replace(old, new)
        (work / f"{model}.tla").write_text(text)
        shutil.copyfile(HERE / f"{model}.cfg", work / f"{model}.cfg")
        options = f"-XX:-UsePerfData -Djava.io.tmpdir={temp} -Duser.home={temp}"
        env = dict(os.environ, HOME=temp, TMPDIR=temp, JAVA_TOOL_OPTIONS=options)
        run = subprocess.run(command + ["-workers", "1", "-cleanup", model],
                             cwd=work, env=env, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=120)
        if mutant:
            if not run.returncode or f"Invariant {invariant} is violated" not in run.stdout:
                raise AssertionError(run.stdout)
            print(f"[PASS] TLC rejected {model} mutant at {invariant}")
        else:
            count = re.search(r"([\d,]+) distinct states found", run.stdout)
            if run.returncode or "No error has been found" not in run.stdout or not count:
                raise AssertionError(run.stdout)
            actual = int(count[1].replace(",", ""))
            assert actual == states, (model, actual, states)
            print(f"[PASS] TLC {model} | {actual} states agree with BFS")


def main():
    if not __debug__:
        raise RuntimeError("Verification requires Python assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"))
    parser.add_argument("--require-tlc", action="store_true")
    args = parser.parse_args()
    start = time.monotonic()
    files = sources(args.stdx)
    checks = bfs.check_bfs()
    check_boundaries()
    check_logging(files)
    smt.main()
    command = tlc_command()
    if command:
        for model, states in checks.items():
            for mutant in (False, True):
                tlc_check(command, model, states, mutant)
    elif args.require_tlc:
        raise RuntimeError("Set JAVA and TLA2TOOLS_JAR or install tlc on PATH")
    else:
        print("[SKIP] TLC unavailable (set JAVA and TLA2TOOLS_JAR or install tlc)")
    findings(files)
    print(f"[PASS] stdx_actors_tls_state in {time.monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
