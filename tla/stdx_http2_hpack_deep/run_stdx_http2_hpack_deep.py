#!/usr/bin/env python3
"""Run locally with python3 run_stdx_http2_hpack_deep.py [--require-tlc]."""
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
from bfs_http2 import check_flow
from check_hpack import check_huffman, check_int, check_table
from check_http2_hpack_smt import main as check_smt

HERE = Path(__file__).resolve().parent
MODEL = "Http2StreamFlowModel"


def sources(root):
    manifest = json.loads((HERE / "anchors.json").read_text())
    assert manifest["suite"] == "tla/stdx_http2_hpack_deep"
    files = {}
    total = 0
    for entry in manifest["anchors"]:
        assert entry["repo"] == "stdx" and entry["symbols"]
        path = root / entry["file"]
        source = path.read_text()
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", source, flags=re.S)
        identifiers = set(re.findall(r"\b[A-Za-z_]\w*\b", code))
        missing = set(entry["symbols"]) - identifiers
        if missing:
            raise AssertionError(f"{path} missing {sorted(missing)}")
        files[path.name] = source
        total += len(entry["symbols"])
    assert "MAX_WINDOW: UInt32 = UInt32(2 ** 31 - 1)" in files["constants.cj"]
    assert "field[0].size + field[1].size + 32" in files["hpack_utils.cj"]
    print(f"[PASS] stdx anchors: {len(files)} files, {total} symbols")
    return files


def findings(files):
    # Report only when the relevant source shape is present. Compute the
    # location from the matched statement so line movement cannot stale it.
    def note(file, pattern, description):
        source = files[file]
        match = re.search(pattern, source)
        if match:
            line = source.count("\n", 0, match.start("site")) + 1
            print(f"[FIND] src/stdx/net/http/{file}:{line} {description}")

    note("http_client2_0.cj",
         r"if \(!seenServerMaxStreamsSetting\) \{\s*synchronized\(streamsLock\) \{\s*"
         r"(?P<site>remoteSettings\[SettingsMaxConcurrentStreams.code\] = DEFAULT_MAX_CONCURRENT_STREAMS)",
         "A later SETTINGS omitting MAX_CONCURRENT_STREAMS resets the peer's previous limit to 1000.")
    note("stream_server2_0.cj",
         r"case ReservedLocal =>[^\n]*\n\s*(?P<site>status = HalfClosedRemote)\s*case _",
         "Push response HEADERS with END_STREAM leave the stream half-closed instead of closed.")
    if "validSetting(k, v)" in files["http_client2_0.cj"]:
        note("utils2_0.cj", r'(?P<site>case _ => throw HttpException\("Unknown HTTP/2 setting\."\))',
             "The client rejects unknown SETTINGS identifiers that should be ignored.")
    note("frame.cj", r"(?P<site>this.increment = readUInt32\(payloadWrapper.data\[\.\.4\]\))\s*"
         r"if \(this.increment == 0 \|\| increment > MAX_WINDOW\)",
         "WINDOW_UPDATE counts the reserved bit as part of the 31-bit increment.")
    for label, prefix in (("SETTINGS", "Settings frame payload length"),
                          ("SETTINGS ACK", "Settings ACK frame payload length"),
                          ("WINDOW_UPDATE", "WindowUpdate frame payload length")):
        note("frame.cj", r'(?P<site>throw HttpConnectionException\(ProtocolError,\s*")' + prefix,
             f"Malformed {label} length raises PROTOCOL_ERROR. RFC 9113 specifies FRAME_SIZE_ERROR.")
    note("http_client2_0.cj",
         r"case df: DataFrame =>\s*(?P<site>localWindow.fetchSub\(df.payloadLen\))",
         "Client DATA receipt debits UInt32 connection credit without checking remaining credit.")
    note("stream_client.cj",
         r"if \(frame.payloadLen > 0\) \{(?:\s*//[^\n]*)*\s*(?P<site>localWindow.fetchSub\(frame.payloadLen\))",
         "Client DATA receipt also lacks the stream credit check before the UInt32 debit.")


def tlc_command():
    if tlc := shutil.which("tlc"):
        return [tlc]
    java = os.getenv("JAVA") or shutil.which("java")
    jar = os.getenv("TLA2TOOLS_JAR")
    candidates = [HERE / "tla2tools.jar", HERE.parent / "existing/tla2tools.jar",
                  HERE.parents[1] / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"),
                  Path("/usr/share/java/tla2tools.jar"), Path("/opt/tla2tools.jar")]
    if jar:
        candidates.insert(0, Path(jar))
    if java:
        for path in candidates:
            if path.is_file():
                return [shutil.which(java) or java, "-Xmx512m", "-XX:+UseParallelGC",
                        "-cp", str(path.resolve()), "tlc2.TLC"]
    return None


def run_tlc(command, mutant=False):
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        for suffix in (".cfg", ".tla"):
            shutil.copyfile(HERE / (MODEL + suffix), Path(temp) / (MODEL + suffix))
        if mutant:
            model = Path(temp) / (MODEL + ".tla")
            original = model.read_text()
            debit = "conn' = conn - n"
            assert original.count(debit) == 1
            model.write_text(original.replace(debit, "conn' = conn"))
        options = os.getenv("JAVA_TOOL_OPTIONS", "")
        options += f" -XX:-UsePerfData -Djava.io.tmpdir={temp} -Duser.home={temp}"
        return subprocess.run(command + ["-workers", "1", "-config", MODEL + ".cfg", MODEL],
                                cwd=temp, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env=dict(os.environ, TMPDIR=temp, JAVA_TOOL_OPTIONS=options), timeout=120)


def check_tlc(count, required):
    command = tlc_command()
    if not command:
        if required:
            raise RuntimeError("TLC unavailable")
        print("[SKIP] TLC unavailable (set JAVA and TLA2TOOLS_JAR to enable)")
        return
    result = run_tlc(command)
    output = result.stdout
    found = re.search(r"([\d,]+) distinct states found", output)
    if result.returncode or "No error has been found" not in output or not found:
        raise RuntimeError(output)
    if int(found[1].replace(",", "")) != count:
        raise RuntimeError(f"TLC found {found[1]} states, BFS found {count}")
    negative = run_tlc(command, mutant=True)
    if not negative.returncode or "StepSafety is violated" not in negative.stdout:
        raise RuntimeError(f"TLC did not detect the omitted connection debit: {negative.stdout}")
    print(f"[PASS] TLC: {count} states agree with BFS, StepSafety caught the omitted debit")


def main():
    if not __debug__:
        raise RuntimeError("use Python without -O to enable all checks")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"))
    parser.add_argument("--require-tlc", action="store_true")
    args = parser.parse_args()
    start = time.monotonic()
    files = sources(args.stdx)
    count, updates = check_flow()
    check_table(updates)
    check_int()
    check_huffman(files["hpack_quick_huffman.cj"])
    check_smt()
    check_tlc(count, args.require_tlc)
    findings(files)
    print(f"[PASS] HTTP/2 and HPACK algorithm checks finished in {time.monotonic() - start:.2f}s")


if __name__ == "__main__":
    main()
