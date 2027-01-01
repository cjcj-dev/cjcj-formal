#!/usr/bin/env python3
"""Run from any directory. Read stdx sources as text only. No crypto calls.

The model assumes successful native operations and representable lengths.
Rejection at public guards stutters. [FIND] records source deviations or
boundary mismatches separately from proof failures and mutation controls.
"""
import argparse
from collections import deque
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import NamedTuple

sys.dont_write_bytecode = True
import check_digest_json_smt as smt

HERE = Path(__file__).resolve().parent
MODEL = "DigestStreamState"
DIG = "src/stdx/crypto/digest/"
SM4 = "src/stdx/crypto/crypto/"
JSON = "src/stdx/encoding/json/"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sources(root):
    anchors = json.loads((HERE / "anchors.json").read_text())
    require(anchors["repo"] == "stdx" and set(anchors["models"]) ==
            {MODEL, "check_digest_json_smt"}, "unexpected anchor schema")
    files = {}
    for entries in anchors["models"].values():
        for entry in entries:
            path = entry["file"]
            if path not in files:
                files[path] = (root / path).read_text(encoding="utf-8")
            text = files[path]
            for word in entry["symbols"]:
                require(re.search(r"\b"+re.escape(word)+r"\b", text), f"{path} missing {word}")
            for pattern in entry.get("patterns", []):
                require(re.search(pattern, text), f"{path} missing /{pattern}/")

    # Resolve SHA224/SHA384 aliases, and check the corresponding C dispatch rows.
    meta = files[DIG+"native.cj"]
    constants = dict(re.findall(r"const (\w+): Int64 = (\w+)", meta))
    wasm = files[DIG+"native/digest_wasm.c"]
    for name, (block, size) in smt.PROFILES.items():
        b = constants[name+"_BLOCK_SIZE"]
        require(int(constants.get(b, b)) == block and int(constants[name+"_DIGEST_LENGTH"]) == size
                and f'"{name}", {name}_DIGEST_SIZE, BLOCK_SIZE_{block},' in wasm
                and re.search(rf"#define {name}_DIGEST_SIZE {size}\b", wasm),
                f"{name} length profile differs from model")
    for name in (*smt.PROFILES, "HMAC"):
        text = files[DIG+name.lower()+".cj"].split("public class "+name+" ")[-1]
        require(len(re.findall(r"if \((?:this\.)?hasFinished\)", text)) == 2
                and "if (to.size != size)" in text and "hasFinished = true" in text
                and "hasFinished = false" in text.split("public func reset()")[-1],
                f"{name} lifecycle differs from model")
    for name in smt.KINDS:
        body = files[JSON+"json_object.cj"].split("public class Json"+name+" ")[1]
        require(re.search(r"func kind\(\): JsonKind\s*\{\s*return Js"+name+r"\b",
                          body.split("public class")[0]), f"Json{name} kind changed")
    tla = (HERE / (MODEL+".tla")).read_text()
    pairs = {(int(b), int(d)) for b, d in re.findall(r"<<(\d+),(\d+)>>", tla)}
    require(pairs == set(smt.PROFILES.values()), "TLA+ length profiles changed")
    print(f"[PASS] anchors in {len(files)} stdx files, digest metadata, guards and JsonKind")
    return files


def locations(files, path, fragment):
    return [f"{path}:{i}" for i, line in enumerate(files[path].splitlines(), 1)
            if fragment in line]


def finding(sites, description):
    require(sites, f"no source location for {description}")
    print(f"[FIND] {', '.join(sites)} {description}")


def boundary_findings(files):
    # Check the unchecked reset result against the context constructor's own contract.
    unchecked = []
    for name in smt.PROFILES:
        stem = name.lower()
        path = DIG+stem+".cj"
        call = f"{stem}Init(this.{stem}Ctx.ptr)"
        if call+"\n        this.hasFinished = false" in files[path]:
            unchecked.extend(locations(files, path, call))
    if unchecked:
        finding(unchecked, "reset discards the native Init result and reopens the digest even "
                "if Init returns failure without throwing")
    hmac = DIG+"hmac.cj"
    if "Int32(this.key.size)" in files[hmac] and "Int32.Max" not in files[hmac]:
        finding(locations(files, hmac, "Int32(this.key.size)"),
                "a positive key length of 2^31 passes the empty-key guard but cannot fit "
                "the Int32 initialization argument (64-bit array length domain)")
    sm4 = SM4+"sm4.cj"
    native = SM4+"native/crypto_wasm.c"
    if "if (iv.size <= 0)" in files[sm4] and "arg > GCM_MAX_NONCE_SIZE" in files[native]:
        finding(locations(files, sm4, "if (iv.size <= 0)") +
                locations(files, native, "arg > GCM_MAX_NONCE_SIZE"),
                "GCM constructor accepts a 129-byte IV which the WASM backend rejects on use")


class State(NamedTuple):
    norm: int
    total: int
    blocks: int
    used: int
    finishes: int
    output: int
    outer: int


def search(block, size, key, bound, bug=None):
    prefix = int(key > 0)
    cut = block-block//8
    limit = bound*block+1
    normalized = size if key > block or (bug == "key" and key == block) else key
    start = State(normalized, 0, prefix, 0, 0, 0, 0)
    queue = deque([start])
    seen = {start}
    chunks = (0, 1, cut-1, cut, block-1, block, block+1, 2*block)
    edges = 0
    while queue:
        s = queue.popleft()
        if s.norm != (key if key <= block else size):
            return "key", s
        if s.finishes:
            if s.finishes != 1 or s.output != size or s.used:
                return "lifecycle", s
            if s.blocks != prefix+(s.total+block//8+block)//block or s.outer != 2*prefix:
                return "final", s
        elif (s.total + block*prefix != s.blocks*block+s.used or
              not 0 <= s.used < block or s.outer or s.output):
            return "conservation", s
        reset = start if bug != "reset" else start._replace(blocks=0)
        successors = [reset]
        for n in chunks:
            if s.total+n > limit:
                continue
            if s.finishes and bug != "postfinish":
                successors.append(s)
                continue
            # Fill an existing partial block before consuming whole blocks.
            left, buf, count = n, s.used, s.blocks
            if buf and left >= block-buf:
                left -= block-buf
                buf = 0
                count += int(bug != "drop")
            while left >= block:
                left -= block
                count += 1
            successors.append(s._replace(total=s.total+n, used=buf+left, blocks=count))
        for dest in (size-1, size, size+1):
            if (s.finishes and bug != "twice") or (dest != size and bug != "destination"):
                successors.append(s)
                continue
            extra = 1 + int(s.used+1 > cut+int(bug == "late"))
            outer = prefix*(2 + int(size+1 > cut))
            successors.append(State(s.norm, s.total, s.blocks+extra, 0,
                                    s.finishes+1, dest, outer))
        edges += len(successors)
        for after in successors:
            if after not in seen:
                seen.add(after)
                queue.append(after)
    require(len(seen) == 2*(limit+1), "BFS missed active or finished totals")
    return len(seen), edges+1  # TLC also counts initial states as generated.


def bfs(config):
    bound = int(re.search(r"MaxBlocks\s*=\s*(\d+)", config)[1])
    states = generated = 0
    for block, size in sorted(set(smt.PROFILES.values())):
        for key in (0, 1, block, block+1):
            count, edges = search(block, size, key, bound)
            require(isinstance(count, int), f"BFS {count} violation {edges}")
            states += count
            generated += edges
    print(f"[PASS] Python BFS {states} states, {generated} generated including initial states")
    for bug, expected in (("drop", "conservation"), ("late", "final"), ("key", "key"),
                          ("reset", "conservation"), ("twice", "lifecycle"),
                          ("postfinish", "lifecycle"), ("destination", "lifecycle")):
        violation, witness = search(64, 32, 64, bound, bug)
        require(violation == expected, f"missed BFS control {bug} ({violation})")
        print(f"[NEG] BFS {bug} violates {violation} at total={witness.total}")
    return generated, states


def tlc(config, counts):
    tools = Path(os.getenv("TLC_HOME", ".tools/tla"))
    jar = next((p.resolve() for p in (
        Path(os.getenv("TLA2TOOLS_JAR") or os.getenv("TLC_JAR") or "tla2tools.jar"),
        HERE/"tla2tools.jar", Path("/opt/tla2tools.jar"), tools/"tla2tools.jar")
        if p.is_file()), None)
    java = shutil.which("java") or str(Path(os.environ.get("JAVA_HOME", tools/"jre"))/"bin/java")
    if not jar or not Path(java).is_file():
        print("[SKIP] TLC needs Java and TLA2TOOLS_JAR")
        return
    for negative in (False, True):
        with tempfile.TemporaryDirectory(dir=HERE, prefix=".tlc-") as name:
            work = Path(name)
            shutil.copyfile(HERE/(MODEL+".tla"), work/(MODEL+".tla"))
            cfg = config.replace("LatePad = FALSE", "LatePad = TRUE") if negative else config
            (work/(MODEL+".cfg")).write_text(cfg)
            args = [java, "-XX:-UsePerfData", "-XX:+UseParallelGC", "-Xmx384m",
                    "-Djava.io.tmpdir="+name, "-Duser.home="+name,
                    "-cp", str(jar), "tlc2.TLC", "-workers", "1", "-metadir", "states", MODEL]
            run = subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, timeout=120, env=dict(os.environ, HOME=name, TMPDIR=name))
            out = run.stdout
            if negative:
                require(run.returncode and "Invariant FinalOK is violated" in out, out)
                print("[NEG] TLC late marker violates FinalOK")
            else:
                match = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found", out)
                require(run.returncode == 0 and match and "No error has been found" in out, out)
                actual = tuple(int(x.replace(",", "")) for x in match.groups())
                require(actual == counts, f"TLC {actual} differs from BFS {counts}")
                print(f"[PASS] TLC agrees with BFS on both counts ({actual[1]} distinct)")


# Structural observation for the DOM, which exposes kind/accessors but no
# JsonValue equality operator. Preserve array order, ignore map insertion
# order, distinguish Bool from Int and compare finite Float64 bits exactly.
def observe(x, numeric=False):
    if isinstance(x, dict):
        return ("Object", frozenset((k, observe(v, numeric)) for k, v in x.items()))
    if isinstance(x, list):
        return ("Array", tuple(observe(v, numeric) for v in x))
    if x is None:
        return ("Null",)
    if type(x) is bool:
        return ("Bool", x)
    if isinstance(x, str):
        return ("String", x)
    if numeric:
        return ("Number", x.as_integer_ratio())
    return ("Int", x) if type(x) is int else ("Float", x.hex())


def quote(s, safe):
    short = dict(zip('\b\t\n\f\r"\\', 'btnfr"\\'))
    out = ['"']
    for c in s:
        if c in short:
            out.append("\\"+short[c])
        elif ord(c) < 32 or ord(c) == 127 or (safe and c == "&"):
            out.append(f"\\u{ord(c):04x}")
        else:
            out.append(c)
    return "".join(out)+'"'


def encode(value, limit, safe=True, depth=0, default_keys=True):
    """Compact writer model. default_keys mirrors heap appendEscape's default."""
    if depth > limit:
        raise ValueError("write depth")
    def child(v):
        return encode(v, limit, safe, depth+1, default_keys)
    if isinstance(value, dict):
        return "{"+",".join(quote(k, default_keys or safe)+":"+child(v)
                            for k, v in value.items())+"}"
    if isinstance(value, list):
        return "["+",".join(map(child, value))+"]"
    if isinstance(value, str):
        return quote(value, safe)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("nonfinite")
        text = format(value, ".15g")
        return text if float(text).hex() == value.hex() else format(value, ".17g")
    if type(value) is int:
        if not -(1 << 63) <= value <= smt.MAX_I64:
            raise ValueError("Int64")
        return str(value)
    if value is None:
        return "null"
    return "true" if value else "false"


def decode(text, limit):
    # Independent JSON grammar oracle with the stdx signed and finite bounds.
    def number(token):
        if any(c in token for c in ".eE"):
            v = float(token)
            if math.isfinite(v):
                return v
        else:
            v = int(token)
            if -(1 << 63) <= v <= smt.MAX_I64:
                return v
        raise ValueError("number range")

    def construct(value, depth):
        if isinstance(value, (list, dict)) and depth+1 > limit:
            raise ValueError("parse depth")
        if isinstance(value, list):
            items = []
            for v in value:
                items.append(construct(v, depth+1))
            return items
        if isinstance(value, dict):
            fields = {}
            for k, v in value.items():
                fields[k] = construct(v, depth+1)
            return fields
        return value
    return construct(json.loads(text, parse_int=number, parse_float=number,
                                parse_constant=number), 0)


def rejects(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


def json_checks(files):
    parser, writer = JSON+"native.cj", JSON+"write_buffer.cj"
    native = JSON+"native/json_string_escape.c"
    read = int(re.search(r"MAX_JSON_PARSE_DEPTH = (\d+)", files[parser])[1])
    write = int(re.search(r"MAX_JSON_WRITE_DEPTH = (\d+)", files[writer])[1])
    heap_default = "appendEscape(strKey)" in files[writer]
    special = ''.join(map(chr, range(128)))+"é汉😀"
    atoms = [None, True, False, -(1 << 63), smt.MAX_I64, 0, 1, 2**53+1,
             -0.0, 1.0, 1.25, 1e-7, 1.2345678901234567, 5e-324, sys.float_info.max,
             "", special, "&", [], {}]
    trees = list(atoms)
    for x in atoms:
        for y in atoms:
            fields = {special: x, "&": [y, x]}
            reverse = dict(reversed(list(fields.items())))
            require(observe(fields) == observe(reverse), "key order affected equality")
            require((observe([x, y]) == observe([y, x])) == (observe(x) == observe(y)),
                    "array order lost")
            trees.extend(([x, y], fields, [{"a": x}, {"a": y}]))
    require(observe(True) != observe(1) != observe(1.0), "tag distinction lost")
    strict_differences = 0
    for v in trees:
        for safe in (True, False):
            wire = encode(v, write, safe, default_keys=heap_default)
            back = decode(wire, read)
            require(observe(v, True) == observe(back, True), f"JSON value mismatch {wire!r}")
            if observe(v) != observe(back):
                strict_differences += 1
            # The first parse can convert an integral float into an integer.
            # The second pass must preserve the resulting tags and signed values.
            again = encode(back, write, safe, default_keys=heap_default)
            require(observe(decode(again, read)) == observe(back), "unstable second pass")
    for bad in ("9223372036854775808", "-9223372036854775809", "1e309", "00", "-01", "1.", "1e"):
        require(rejects(decode, bad, read), f"oracle accepted {bad}")
    for bad in (math.inf, -math.inf, math.nan):
        require(rejects(encode, bad, write), "non-finite output")
    print(f"[PASS] {2*len(trees)} bounded JSON numeric-value roundtrips, both escape modes")
    if strict_differences:
        finding(locations(files, native, '"%.15g",') +
                locations(files, parser, "return JsonInt(value)") +
                locations(files, parser, "return JsonInt(localValue)"),
                f"{strict_differences} tag-sensitive roundtrips differ. JsonFloat(1.0) emits 1 "
                "and returns JsonInt(1). -0.0 emits -0 and loses its sign on integer parse")
    for key in ("strKey", "key"):
        sites = locations(files, writer, f"appendEscape({key})")
        if sites and quote("&", True) != quote("&", False):
            finding(sites, "heap "+("compact" if key == "strKey" else "formatted")+
                    " object writer ignores htmlSafe=false for keys, escaping & as \\u0026")
    # At depth d, a scalar leaf has d enclosing containers. An empty
    # container at the same depth adds one more level for the reader.
    for depth in (read, read+1):
        wire = "["*depth + "]"*depth
        require(rejects(decode, wire, read) == (depth > read), "reader depth boundary")
        tree = json.loads(wire)
        if depth > read and not rejects(encode, tree, write):
            finding(locations(files, writer, "if (depth > MAX_JSON_WRITE_DEPTH)") +
                    locations(files, parser, "if (parser.depth > MAX_JSON_PARSE_DEPTH)"),
                    f"writer accepts {depth} nested arrays ending in [] but fromStr rejects them")
    for prefix, radix in (("b", "Binary"), ("o", "Octal"), ("x", "Hex")):
        token = "0"+prefix+"1"
        sites = locations(files, parser, "return "+radix)
        if sites and rejects(json.loads, token) and int(token, 0) == 1:
            finding(sites, f"parseNumberSystem permits {token} via radix-aware Int64.parse, "
                    "outside the strict JSON decimal grammar")


def main():
    start = time.monotonic()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stdx", type=Path, default=os.environ.get("STDX_ROOT", "repos/cjcj-stdx"))
    root = ap.parse_args().stdx.resolve()
    files = sources(root)
    boundary_findings(files)
    config = (HERE/(MODEL+".cfg")).read_text()
    counts = bfs(config)
    json_checks(files)
    smt.main()
    tlc(config, counts)
    print(f"[PASS] suite completed in {time.monotonic()-start:.2f}s. [FIND] is non-blocking.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as e:
        sys.exit(f"[FAIL] {e}")
