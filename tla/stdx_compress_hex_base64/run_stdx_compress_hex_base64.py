#!/usr/bin/env python3
"""Run from any directory. Use --require-tlc to fail if TLC is unavailable.

The suite reads stdx to check source anchors and locate findings. The proofs
concern algorithmic models. No Cangjie compilation or native codec is needed.
Z3 checks byte groups and length arithmetic separately. Unique concatenation
of complete groups and a single canonical tail gives the string round trip.
Hex has a unique lowercase output after case and whitespace normalization.
TLC and BFS bound the control states, with zlib progress conditional on
the native status and availability contract described in TarZlibStream.tla.
"""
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
from bfs_streams import check_bfs
from check_encoding_tar_smt import main as check_smt
from check_formats import check_codecs, check_headers, checksum, pax_records

HERE = Path(__file__).resolve().parent
MODEL = "TarZlibStream"


def anchors(root):
    manifest = json.loads((HERE / "anchors.json").read_text())
    assert manifest["repo"] == "stdx"
    files = {}
    for group in manifest["models"].values():
        for anchor in group:
            path = anchor["file"]
            text = (root / path).read_text()
            code = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
            missing = set(anchor["symbols"]) - set(re.findall(r"\b[A-Za-z_]\w*\b", code))
            assert not missing, (path, missing)
            for pattern in anchor.get("patterns", []):
                assert re.search(pattern, code), (path, pattern)
            files[Path(path).name] = (path, text)
    print(f"[PASS] stdx source anchors in {len(files)} files")
    return files


def findings(files):
    """Only report observations whose source branch is present in this checkout."""
    def note(name, pattern, explanation):
        path, text = files[name]
        match = re.search(pattern, text)
        if match:
            line = text.count("\n", 0, match.start("site")) + 1
            print(f"[FIND] {path}:{line} {explanation}")

    # The checksum field is zero but the name byte is nonzero.
    block = b"a" + bytes(511)
    if checksum(block) == 353 and not any(block[148:156]):
        note("tar_header_buffer.cj", r"(?P<site>if \(checksumBuffer\.isAllZero\(\)\))\s*"
             r"\{\s*return None\s*\}",
             "Eight NUL checksum bytes signal EOF even on a nonzero header (name 'a', expected sum 353).")
    if pax_records(b"6 a=x\n7") == ({b"a": b"x"}, b"7"):
        note("tar_reader.cj", r"(?P<site>if \(state != PaxDataState\.Length\))\s*"
             r"\{\s*throw [^\n]+\s*\}\s*return result",
             r"readPaxData accepts '6 a=x\n7' and silently drops the incomplete next length.")
    note("tar_reader.cj", r"(?P<site>nextPaxGlobalDataBytes \+= key.size)\s*"
         r"if \(let Some\(oldValue\)[^\n]+\{\s*nextPaxGlobalDataBytes -= oldValue.size\s*\}"
         r"\s*nextPaxGlobalDataBytes \+= value.size",
         "Replacing global PAX uid=1 with uid=2 counts 7 bytes for a 4-byte key/value pair.")
    note("ustar_tar_entry.cj", r"name = _header\.name\[0\.\.i\]\s*"
         r"(?P<site>prefix = _header\.name\[i \+ 1\.\.name\.size\])",
         "For a 60-byte directory and 50-byte basename, name.size becomes 60 and the prefix slice is [61..60].")
    note("parse.cj", r"(?P<site>if \(c == b'\.'\))\s*\{\s*isDecimal = true\s*i\+\+\s*continue",
         "parsePaxTimestamp accepts a second decimal point, interpreting 1.2.3 as 1.23.")
    note("zlib_stream.cj", r"(?P<site>if \(writeStarted\))\s*\{\s*finishDeflate\(\)\s*\}"
         r"\s*\}\s*finally\s*\{\s*deflater\.deflateEnd",
         "Closing an unwritten CompressOutputStream skips Finish, so GzipFormat emits no empty gzip member.")
    note("zlib_stream.cj", r"if \(deflater.needsInput\(\)\) \{\s*if \(!getInput\(\)\) \{\s*"
         r"if \(!readStarted\) \{\s*(?P<site>return outBufCursor)",
         "CompressInputStream returns EOF before Finish on empty input, also omitting the gzip member.")


def tlc_command():
    if not os.environ.get("TLA2TOOLS_JAR") and (tlc := shutil.which("tlc")):
        return [tlc]
    # Standard installations, followed by the shared build host's unpacked tools.
    unpacked = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = os.environ.get("JAVA") or shutil.which("java") or str(unpacked / "jre/bin/java")
    configured = os.environ.get("TLA2TOOLS_JAR")
    roots = [HERE, HERE.parent / "existing", HERE.parents[1], Path("/opt"),
             Path("/usr/share/java"), Path("/usr/local/lib"), unpacked]
    candidates = [Path(configured)] if configured else [p / "tla2tools.jar" for p in roots]
    jar = next((path.resolve() for path in candidates if path.is_file()), None)
    if jar and shutil.which(java):
        return [str(Path(shutil.which(java)).resolve()), "-XX:+UseParallelGC", "-Xmx512m",
                "-cp", str(jar), "tlc2.TLC"]
    if configured:
        raise RuntimeError("TLA2TOOLS_JAR needs a readable jar and Java")
    return None


def check_tlc(count, required, deadline):
    command = tlc_command()
    if not command:
        if required:
            raise RuntimeError("TLC unavailable")
        print("[SKIP] TLC unavailable. Supply tlc or JAVA and TLA2TOOLS_JAR.")
        return

    def execute(old=None, new=None):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as tmp:
            spec = (HERE / f"{MODEL}.tla").read_text()
            if old:
                assert spec.count(old) == 1
                spec = spec.replace(old, new)
            (Path(tmp) / f"{MODEL}.tla").write_text(spec)
            shutil.copyfile(HERE / f"{MODEL}.cfg", Path(tmp) / f"{MODEL}.cfg")
            flags = (f" -XX:-UsePerfData -Djava.io.tmpdir={tmp} -Duser.home={tmp}"
                     " -Duser.language=en -Duser.country=US")
            env = dict(os.environ, TMPDIR=tmp, HOME=tmp,
                       JAVA_TOOL_OPTIONS=os.environ.get("JAVA_TOOL_OPTIONS", "")+flags)
            return subprocess.run(command + ["-workers", "1", "-config", f"{MODEL}.cfg", MODEL],
                                  cwd=tmp, env=env, text=True, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, timeout=max(1, deadline-time.monotonic()))

    result = execute()
    found = re.search(r"([\d,]+) distinct states found", result.stdout)
    if result.returncode or not found or "No error has been found" not in result.stdout:
        raise RuntimeError(result.stdout)
    assert int(found[1].replace(",", "")) == count, result.stdout
    print(f"[PASS] TLC invariants and fair termination, {count} states agree with BFS")
    for old, new, inv in [
        ("!.wire = @ + Pad(s.size)", "!.wire = @", "TarSafety"),
        ("!.used = @ + took", "!.used = @", "ZlibSafety"),
    ]:
        bad = execute(old, new)
        if not bad.returncode or f"Invariant {inv} is violated" not in bad.stdout:
            raise RuntimeError(f"TLC failed to catch {old} -> {new}\n{bad.stdout}")
        print(f"[CONTROL] TLC {inv} caught deletion of {old}")


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so assertions are checked")
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=Path("repos/cjcj-stdx"))
    parser.add_argument("--require-tlc", action="store_true")
    args = parser.parse_args()
    sources = anchors(args.stdx)
    check_codecs()
    check_headers()
    count = check_bfs()
    check_smt()
    check_tlc(count, args.require_tlc, start+180)
    findings(sources)
    print(f"[PASS] stdx_compress_hex_base64 in {time.monotonic()-start:.2f}s")


if __name__ == "__main__":
    main()
