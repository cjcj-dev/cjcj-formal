#!/usr/bin/env python3
"""Run the pinned stdx format checks from any working directory."""
import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

import bfs_formats as bfs

HERE = Path(__file__).resolve().parent
PIN = "653bf585dcad6b2ffefadc3166d8816c0b7ac142"
DEFAULT = "/root/cj_build/wt_010_stdx"
MODEL = "SpecStdxFormats"
TOOLS = Path("/tmp/npt_tlc_dl")
SDK = Path("/root/playground-cj-sts-1.2.0-20260929/sdk-native/cangjie")


def sources(root):
    head = "unversioned"
    if (root / ".git").exists() and shutil.which("git"):
        head = subprocess.check_output(["git", "--no-optional-locks", "-C", str(root),
                                        "rev-parse", "HEAD"], text=True).strip()
    print(f"[SOURCE] {root} HEAD={head[:8]} target={PIN[:8]}")
    files = {}
    for row in (HERE / "sources.sha256").read_text().splitlines():
        digest, name = row.split("  ")
        data = (root / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"source differs from {PIN[:8]} at {name}")
        files[name] = data.decode()
    anchors = json.loads((HERE / "anchors.json").read_text())
    if anchors["repo"] != "stdx" or not anchors["anchors"]:
        raise ValueError("invalid anchor schema")
    count = 0
    for item in anchors["anchors"]:
        name = item["file"]
        code = files[name]
        if item["repo"] != "stdx" or not item["symbols"]:
            raise ValueError(f"bad anchor entry {name}")
        for symbol in item["symbols"]:
            if not re.search(r"\b" + re.escape(symbol) + r"\b", code):
                raise ValueError(f"missing {name} {symbol}")
            count += 1
        for pattern in item.get("patterns", []):
            if not re.search(pattern, code):
                raise ValueError(f"missing {name} /{pattern}/")
    print(f"[PASS] {len(files)} pinned files, {count} symbol anchors and source patterns")
    return files


def execute(command, work, timeout=120, negative=False, **env):
    child = dict(os.environ)
    for key in ("TMPDIR", "TMP", "TEMP", "HOME", "XDG_CACHE_HOME"):
        child[key] = str(work)
    child.update(env)
    proc = subprocess.run(command, cwd=work, env=child, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    if bool(proc.returncode) != negative:
        raise RuntimeError(f"{command[0]} returned {proc.returncode}\n{proc.stdout}")
    return proc.stdout


def frozen(value):
    return tuple(map(frozen, value)) if isinstance(value, list) else value


def tlc(work):
    cfg = (HERE / f"{MODEL}.cfg").read_text()
    bound = int(re.search(r"\bBound\s*=\s*(\d+)", cfg)[1])
    expected = bfs.explore(bound)
    bfs.negative_controls(expected)
    print(f"[PASS] Python BFS {len(expected)} states, depth {bound}, 12 negative controls")
    java = os.environ.get("JAVA") or (str(TOOLS / "jre/bin/java") if (TOOLS / "jre/bin/java").is_file() else shutil.which("java") or "java")
    jar_cand = next((p for p in (os.environ.get("TLA2TOOLS_JAR"), str(TOOLS / "tla2tools.jar"), "/usr/local/lib/tla2tools.jar", "/usr/share/java/tla2tools.jar") if p and Path(p).is_file()), None)
    if not jar_cand:
        raise RuntimeError("tla2tools.jar not found")
    jar = Path(jar_cand).resolve()
    for fault, invariant in enumerate((None, "Soundness", "Completeness")):
        wd = work / f"tlc{fault}"
        wd.mkdir()
        shutil.copyfile(HERE / f"{MODEL}.tla", wd / f"{MODEL}.tla")
        (wd / f"{MODEL}.cfg").write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
        cmd = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx384m",
               f"-Duser.home={wd}", f"-Djava.io.tmpdir={wd}", "-Duser.language=en",
               "-Duser.country=US", "-cp", str(jar), "tlc2.TLC", "-workers", "1",
               "-seed", "21", "-fp", "1", "-config", f"{MODEL}.cfg"]
        if not fault:
            cmd += ["-dump", "graph"]
        output = execute(cmd + [MODEL], wd, negative=bool(fault))
        if fault:
            if f"Invariant {invariant} is violated" not in output:
                raise RuntimeError(f"unexpected TLC failure\n{output}")
            print(f"[NEG] TLC Fault={fault} violates {invariant}")
            continue
        found = re.search(r"([\d,]+) distinct states found", output)
        if not found or "No error has been found" not in output:
            raise RuntimeError(output)
        dump = next(wd.glob("graph*")).read_text()
        actual = {}
        for raw in re.split(r"State \d+:\s*s = ", dump)[1:]:
            k, t, result = frozen(json.loads(raw.replace("<<", "[").replace(">>", "]")))
            if (k, t) in actual:
                raise AssertionError(("nondeterministic result", k, t))
            actual[k, t] = result
        if int(found[1].replace(",", "")) != len(actual):
            raise AssertionError("incomplete TLC state dump")
        bfs.compare(actual, expected)
        print(f"[PASS] TLC Soundness + Completeness, all {len(actual)} states match BFS")


def probe(work, files):
    sdk = Path(os.environ.get("STDX_PROBE_SDK", SDK)).resolve()
    compiler = sdk / "bin/cjc"
    if not compiler.exists() and "STDX_PROBE_SDK" not in os.environ:
        print("[SKIP] Cangjie SDK unavailable, using pinned source witnesses")
        return None
    wd = work / "probe"
    wd.mkdir()
    # Use a single local package for internal header access. Cangjie 1.2.0
    # requires spelling the byte conversion as UInt8(i) in the URL table.
    for name, code in files.items():
        path = Path(name)
        if path.suffix == ".cj" and path.name != "serialization.cj":
            code = re.sub(r"^package .*", "package check", code, flags=re.M)
            if path.name == "url_util.cj":
                code = code.replace("isByteInSet(Byte(i), mask)", "isByteInSet(UInt8(i), mask)")
            (wd / (path.parent.name + "_" + path.name)).write_text(code)
        if path.name in ("tar_native_unix.c", "zlib.c"):
            (wd / path.name).write_text(code)
    shutil.copyfile(HERE / "Probe.cj", wd / "probe.cj")
    libs = ["runtime/lib/linux_x86_64_cjnative", "lib/linux_x86_64_cjnative", "tools/lib"]
    env = dict(CANGJIE_HOME=str(sdk), PATH=f"{sdk}/bin:{os.environ['PATH']}",
               LD_LIBRARY_PATH=":".join(str(sdk / lib) for lib in libs))
    execute(["cc", "-fPIC", "-c", "tar_native_unix.c", "zlib.c"], wd)
    execute([str(compiler), "-Woff", "all", "-p", ".", "tar_native_unix.o", "zlib.o",
             "-lz", "-o", "probe"], wd, **env)
    output = execute(["./probe"], wd, **env).splitlines()
    if "ok" not in output:
        raise RuntimeError(f"probe failed {output}")
    print("[PASS] Cangjie 4-package replay on temporary copies (Byte alias spelled UInt8)")
    return set(output)


def findings(files, witnessed):
    # Reproduce the three discrepancies independently of the safe-domain
    # proof. Locate the decisive source expressions, not guessed line numbers.
    url = "src/stdx/encoding/url/url.cj"
    dm = "src/stdx/serialization/serialization/serializable.cj"
    malformed = "/%GG/../a"
    erased = bfs.remove_dots(malformed)
    schema, raw, auth = "x", "/a", False
    rendered = schema + ":" + ("//" if auth or (schema and raw) else "") + raw
    # Option.Some delegates to its payload, inner None produces DataModelNull.
    outer = ("Some", ("None",))
    def encode(v):
        return None if v[0] == "None" else encode(v[1])
    decoded = ("None",) if encode(outer) is None else outer
    cases = [
        ("erased", url, "_rawPath = normalizePath(rawPath)",
         bfs.url((7, 6, 1)) == bfs.BAD and erased == "/a",
         "URL.parse accepts http://h/%GG/../a as http://h/a before checking %GG"),
        ("authority", url, "if (hasAuthority || (!_scheme.isEmpty() && !_rawPath.isEmpty()))",
         rendered == "x:///a", "URL.toString changes x:/a to x:///a (adds empty authority)"),
        ("nested", dm, "case Some(x) => x.serialize()", decoded != outer,
         "Option<Option<Int64>> loses Some(None) on roundtrip, returning None"),
    ]
    for key, file, expression, mismatch, msg in cases:
        if not mismatch:
            raise AssertionError(f"invalid witness {key}")
        if witnessed is not None and key not in witnessed:
            print(f"[INFO] {key} not reproduced by SDK")
            continue
        code = files[file]
        if expression not in code:
            print(f"[FIXED] {file} {key}")
            continue
        line = code.count("\n", 0, code.index(expression)) + 1
        print(f"[FIND-UNSOUND] {file}:{line} {msg}")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=os.getenv("STDX_ROOT") or DEFAULT)
    args = parser.parse_args()
    files = sources(args.stdx.expanduser().resolve())
    with tempfile.TemporaryDirectory(dir=HERE, prefix=".run-") as tmp:
        work = Path(tmp)
        tlc(work)
        print(execute([sys.executable, "-B", str(HERE / "check_spec_stdx_formats_smt.py")],
                      work, timeout=120), end="")
        findings(files, probe(work, files))
    print(f"[PASS] stdx formats suite in {time.monotonic()-start:.2f}s (findings are non-blocking)")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as e:
        sys.exit(f"[FAIL] {e}")
