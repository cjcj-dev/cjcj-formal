#!/usr/bin/env python3
"""Wave 36: prove the bodied L0 stdlib symbols and the deep invariants from the live source, and kill their mutants."""
from paired_smt import source_root, check_z3
import multiprocessing as mp
import os
import re
import sys
import time
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import z3  # noqa: E402

from cparse import TYPES, Drift, Parser, lex, num, preprocess  # noqa: E402
from engine import FLOATS, Exec, State, V, conj  # noqa: E402
sys.modules.setdefault("run", sys.modules[__name__])
import invariants  # noqa: E402
import specs  # noqa: E402

SUITE = "deep_stdlib_l0_w36"
STD = source_root("stdlib") / "stdlib/libs/std"
TIMEOUT_MS = 5000
SYSTEM = {"NULL": 0, "nullptr": 0, "INT_MAX": 2**31 - 1, "UINT64_MAX": 2**64 - 1, "EINVAL": 28, "ENOTSUP": 58, "EAFNOSUPPORT": 5, "EPROTONOSUPPORT": 66, "ENOPROTOOPT": 50,
          "EBADF": 8, "EMFILE": 33, "ENFILE": 41, "ETIMEDOUT": 73, "EAGAIN": 6, "EPERM": 1, "AF_INET": 1, "AF_INET6": 2, "GENERIC_READ": 0x80000000, "GENERIC_WRITE": 0x40000000,
          "FILE_ATTRIBUTE_REPARSE_POINT": 0x400, "FILE_ATTRIBUTE_DIRECTORY": 0x10, "STD_INPUT_HANDLE": 0xFFFFFFF6, "STD_OUTPUT_HANDLE": 0xFFFFFFF5, "STD_ERROR_HANDLE": 0xFFFFFFF4,
          "FILE_TYPE_CHAR": 2, "CLOCK_REALTIME": 0, "CLOCK_MONOTONIC": 1, "RTLD_DEFAULT": 0, "std::memory_order_acquire": 2, "std::memory_order_relaxed": 0, "RUSAGE_SELF": 0,
          "PROC_PIDTASKINFO": 4, "PROC_PIDVNODEPATHINFO": 9, "_SC_NPROCESSORS_ONLN": 84, "CTL_HW": 6, "HW_AVAILCPU": 25, "HW_NCPU": 3}
GLOBAL = {"errno": (32, 1), "socketError": (32, 1), "numCPU": (32, 1), "g_frame": (32, 1)}


def constants(path):
    """Integer macros and enumerators of the file and its sibling headers."""
    text = path.read_text(encoding="utf-8-sig")
    out = {}
    for t in [h.read_text(encoding="utf-8-sig") for h in sorted(path.parent.glob("*.h"))] + [text]:
        for m in re.finditer(r"^#\s*define\s+(\w+)[ \t]+\(?\s*(-?(?:0[xX][0-9a-fA-F]+|\d+))[uUlL]*\s*\)?[ \t]*(?://.*|/\*.*)?$|\b([A-Z][A-Z0-9_]+)\s*=\s*(-?(?:0[xX][0-9a-fA-F]+|\d+))\s*[,}\n]", t, re.M):
            out[m[1] or m[3]] = int(m[2] or m[4], 0)
        for body in re.findall(r"\benum\s*\w*\s*\{([^}]*)\}", re.sub(r"//[^\n]*|/\*.*?\*/|^[ \t]*#[^\n]*", "", t, flags=re.S | re.M)):
            nxt = 0
            for item in body.split(","):
                m = re.fullmatch(r"\s*(\w+)\s*(?:=\s*(0[xX][0-9a-fA-F]+|\d+)\s*)?", item)
                if not m:
                    break
                nxt = int(m[2], 0) if m[2] else nxt
                out[m[1]], nxt = nxt, nxt + 1
        m = re.search(r"MAX_TRANSFER\s*=?\s*\(?\(1u?\s*<<\s*(\d+)\)\s*-\s*1", t)
        if m:
            out["MAX_TRANSFER"] = (1 << int(m[1])) - 1
    return out | SYSTEM


def function(text, line, name):
    """(header, body) of the function whose declaration starts on `line`."""
    src = "\n".join(text.split("\n")[line - 1:])
    head = src.index("(", src.index(name.split(".")[-1]) if re.match(r"\w", name.split(".")[-1]) else 0)
    i = depth = 0
    for m in re.finditer(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])+\'|[(){}]', src, re.S):
        c = m[0]
        if len(c) > 1 or m.start() < head:
            continue
        if c == "{" and depth == 0:
            i, depth = m.start(), 1
        elif i and c in "{}":
            depth += 1 if c == "{" else -1
            if depth == 0:
                return src[:i], src[i:m.end()], src[head + 1:src.rindex(")", 0, i)]
        elif not i and c in "()":
            pass
    raise Drift(f"no body at line {line} for {name}")


def parameters(text):
    out = []
    for p in text.split(","):
        ids = [t[1] for t in lex(re.sub(r"__attribute__\(\(\w+\)\)", "", p)) if t[0] == "id" or t[1] == "*"]
        if len(ids) > 1:
            ty = " ".join(t for t in ids[:-1] if t not in ("const", "struct", "enum", "*")) + "*" * ids.count("*")
            out.append((ty, ids[-1]))
    return out


def paths(file, line, name, defs, extra, edit=None):
    path = STD / file
    text, cj = path.read_text(encoding="utf-8-sig"), path.suffix == ".cj"
    head, body, params = function(text, line, name)
    if name.split(".")[-1] not in head:
        raise Drift(f"{file}:{line} no longer declares {name}")
    if edit:
        if edit[0] not in body:
            raise Drift(f"{file}:{line} mutation target {edit[0]!r} not found")
        body = body.replace(edit[0], edit[1], 1)
    types = {k: v for k, v in extra.items() if k in ("order", "mulUF")} | GLOBAL
    if "TICKS_TO_NANOSECONDS" in body:
        types["TICKS_TO_NANOSECONDS"] = "f"
    env, consts = {}, constants(path)
    funcs = {}
    for f in extra.get("inline", ()):
        ln = next(i for i, l in enumerate(text.split("\n"), 1) if re.search(rf"\b{f}\(const uint8_t\*", l))
        h, b, ps = function(text, ln, f)
        funcs[f] = (parameters(ps), "uint32_t", Parser(preprocess(b, defs)).block())
    x = Exec(consts, cj=cj, types=types, funcs=funcs)
    if cj:
        ty = FLOATS[extra["this"]] if extra["this"] in FLOATS else TYPES[extra["this"]]
        if "@OverflowWrapping" not in "\n".join(text.split("\n")[line - 4:line]) and extra["this"][0] == "U":
            raise Drift(f"{file}:{line} is no longer @OverflowWrapping")
        env = {"this": x.sym("this", ty), "arg": x.sym("arg", (8, 0))}
        tree = [("return", Parser(body, True).valblock())]
    else:
        plist = parameters(params)
        for t, n in plist:
            env[n] = x.sym(n, x.typ(t) or (32, 0))
        body = preprocess(body, defs)
        if edit and edit[0] == "{":
            env["g_frame"] = x.sym("g_frame", (32, 1))
        tree = Parser(body).block()
    done = x.run(tree, State(env))
    if not cj:  # C converts the operand of `return` to the declared result type
        ids = [t[1] for t in lex(head[:head.index(name)]) if t[1] not in ("extern", "static", "inline", "const", "eof", "")]
        rty = x.typ(" ".join(i for i in ids if i != "*") + "*" * ids.count("*"))
        for s in done:
            s.ret = x.convert(s.ret, rty)
    return [specs.P(x, s, defs, params) for s in done]


def check(vc):
    s = z3.Solver()
    s.set("timeout", TIMEOUT_MS)
    s.add(vc)
    return str(check_z3(s)), s


def violation(ps, contract):
    out = []
    for p in ps:
        out.append(z3.And(conj(p.s.pc), z3.Not(contract(p))))
    return z3.Or(*out)


def symbol_task(row):
    file, line, name, contract, mutants, configs, summary = row
    mid = "l0_" + re.sub(r"\W+", "_", f"{file.replace('/native', '')}_{line}_") + re.sub(r"\W", lambda m: {"+": "add", "-": "sub"}.get(m[0], "_"), name)
    n = 0
    for defs, extra in configs:
        ps = paths(file, line, name, defs, extra)
        n += len(ps)
        parts = extra.get("parts", 1)  # large goals are proved one conjunct at a time
        for k in range(parts):
            r, s = check(violation(ps, contract if parts == 1 else lambda p: contract(p, k)))
            if r != "unsat":
                break
        if r != "unsat":
            return mid, f"[FAIL] {mid}/fixed: z3 {r.upper()} (config {sorted(defs)}) {str(s.model())[:300] if r == 'sat' else ''}", None
    killed = []
    for old, new in mutants:
        got = "no applicable configuration"
        for defs, extra in configs:
            r, _ = check(violation(paths(file, line, name, defs, extra, (old, new)), contract))
            if r == "sat":
                got = r
                break
            got = r
        if got != "sat":
            return mid, f"[FAIL] {mid}/neg: z3 {got.upper()} ({old!r} -> {new!r})", None
        killed.append(f"{' '.join(old.split())} -> {' '.join(new.split()) or 'removed'}")
    return mid, f"[PASS] {mid}/fixed: z3 UNSAT ({summary}; {n} paths, {len(configs)} configs)", f"[PASS] {mid}/neg: z3 SAT ({'; '.join(killed)})", len(killed)


def guarded(job):
    kind, i = job  # rows hold lambdas, so workers look them up after fork
    row = (specs if kind == "l0" else invariants).ROWS[i]
    try:
        return (symbol_task if kind == "l0" else invariants.task)(row)
    except Exception as e:  # any drift or unsupported construct is a failure, never a skip
        where = traceback.extract_tb(e.__traceback__)[-1]
        return f"{row[0]}:{row[1]}", f"[FAIL] {row[0]}:{row[1]} {row[2]}: {type(e).__name__}: {e} ({Path(where.filename).name}:{where.lineno})", None


def main():
    t0 = time.time()
    jobs = [("l0", i) for i in range(len(specs.ROWS))] + [("inv", i) for i in range(len(invariants.ROWS))]
    with mp.get_context("fork").Pool(min(16, os.cpu_count() or 4)) as pool:
        res = pool.map(guarded, jobs, chunksize=1)
    bad = [r for r in res if r[2] is None]
    for r in res:
        print(r[1])
        if r[2]:
            print(r[2])
    ids = [r[0] for r in res]
    if len(set(ids)) != len(ids):
        bad.append("duplicate model ids")
        print("[FAIL] duplicate model ids")
    wall = time.time() - t0
    if bad:
        print(f"FAIL {SUITE}: {len(bad)} of {len(res)} models failed ({wall:.2f}s)")
        return 1
    print(f"PASS {SUITE}: {len(res)} proofs UNSAT, {sum(r[3] for r in res)} negative controls caught ({wall:.2f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
