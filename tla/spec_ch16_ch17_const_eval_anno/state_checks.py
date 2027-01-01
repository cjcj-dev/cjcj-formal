"""Independent finite exploration and exact TLC state-set comparison."""

import os
import re
import shutil
import subprocess
from collections import deque
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from check_spec_const_anno_smt import TARGETS

HERE = Path(__file__).resolve().parent
TOOLS = Path(os.getenv("TLC_HOME", ".tools/tla"))
BOOL = (False, True)
ALL = frozenset(TARGETS)
OMIT = frozenset(["omitted"])
CONTROLS = {1: "Soundness", 2: "Completeness", 3: "Soundness", 4: "Completeness"}


def requests():
    masks = [OMIT, frozenset(), ALL, frozenset(["Type", "Init"])]
    masks.extend(frozenset([site]) for site in ALL)
    for family, kinds, qualifiers in [
        ("Var", "global static local instance extend", BOOL),
        (
            "Expr",
            "literal tuple varray array interpolation name param this super lambda call "
            "ordinaryCall enum memberCall op control field property tupleIndex varrayIndex effect",
            BOOL,
        ),
        ("Func", "global static scalar enum interface class struct", BOOL),
        (
            "Init",
            "class classVar struct structVar",
            "none Object explicitConst implicitConst ordinary missing".split(),
        ),
        ("Meta", "class struct enum interface open abstract sealed function", BOOL),
        ("Apply", " ".join(TARGETS) + " local expression", masks),
        ("Eval", "value overflow exception", "throw wrap saturate".split()),
    ]:
        yield from product([family], kinds.split(), qualifiers, BOOL, BOOL)


def legal(request):
    f, k, a, b, c = request
    if f == "Var":
        return k in {"local", "global", "static"} and a and b and c
    if f == "Expr":
        plain = "literal tuple varray name lambda call enum memberCall op control field tupleIndex".split()
        return b and c and (k in plain or (a and k in {"param", "this", "super"}))
    if f == "Func":
        return b and (k in {"global", "static", "scalar", "enum", "interface"} or (a and not c))
    if f == "Init":
        parent_ok = a in {"none", "Object", "explicitConst", "implicitConst"}
        return b and c and (k in {"struct", "structVar"} or (k == "class" and parent_ok))
    if f == "Meta":
        return k == "class" and a and b and c
    if f == "Apply":
        return b and c and k in (ALL if a == OMIT else a)
    if f == "Eval":
        return b and {"value": True, "overflow": a in {"wrap", "saturate"}, "exception": c}[k]
    raise ValueError(f)


def step(state, fault):
    r, phase, ok = state
    f, k, a, b, c = r
    if phase == 2:
        return state
    if phase == 0:
        if f == "Var":
            ok = a and k not in {"instance", "extend"}
        elif f == "Expr":
            forbidden = {"array", "interpolation", "ordinaryCall", "property", "varrayIndex", "effect"}
            if fault == 3:
                forbidden.remove("property")
            if fault == 4:
                forbidden.add("tuple")
            ok = k not in forbidden and (a or k not in {"param", "this", "super"})
        elif f == "Func":
            ok = a or k not in {"class", "struct"}
        elif f == "Init":
            ok = k != "classVar" and not (k == "class" and a in {"ordinary", "missing"})
        elif f == "Meta":
            ok = a and k not in {"struct", "enum", "interface", "function", "abstract", "open", "sealed"}
        elif f == "Apply":
            ok = k in ALL and ("omitted" in a or k in a or (fault == 1 and not a))
        elif f == "Eval":
            ok = not (k == "overflow" and a == "throw")
        return r, 1, ok
    if f == "Func":
        c = not (k in {"struct", "class"} and c)
    elif f == "Eval":
        c = k != "exception" or c
    elif f == "Apply" and fault == 2 and k == "Parameter":
        c = False
    return r, 2, ok and b and c


def bfs(fault):
    queue = deque((r, 0, True) for r in requests())
    reached, errors, coverage = set(queue), set(), set()
    while queue:
        state = queue.popleft()
        r, phase, ok = state
        if phase == 2:
            coverage.add((r[0], ok))
            if ok != legal(r):
                errors.add("Soundness" if ok else "Completeness")
                if not fault:
                    raise AssertionError(f"BFS counterexample {state}")
        successor = step(state, fault)
        if successor not in reached:
            reached.add(successor)
            queue.append(successor)
    expected = {CONTROLS[fault]} if fault else set()
    if errors != expected or len(coverage) != 14:
        raise AssertionError(f"BFS fault={fault} errors={errors} coverage={coverage}")
    return reached


def decode_dump(path):
    # Only strings, sets of strings and Booleans occur in these TLC tuples.
    out = set()
    for block in re.split(r"(?m)^State \d+:\s*", path.read_text())[1:]:
        payload = re.search(r"request = <<(.*?)>>", block, re.S)[1]
        parts = re.findall(r'\{[^}]*\}|"[^"]*"|TRUE|FALSE', payload)

        def decode(s):
            if s.startswith("{"):
                return frozenset(re.findall('"([^"]+)"', s))
            if s.startswith('"'):
                return s[1:-1]
            return s == "TRUE"

        r = tuple(map(decode, parts))
        phase = int(re.search(r"phase = (\d+)", block)[1])
        out.add((r, phase, "ok = TRUE" in block))
    return out


def tlc(fault, expected):
    java = TOOLS / "jre/bin/java"
    jar_env = os.environ.get("TLA2TOOLS_JAR")
    jar = next((Path(p) for p in (jar_env, TOOLS / "tla2tools.jar", Path("/usr/local/lib/tla2tools.jar"), Path("/usr/share/java/tla2tools.jar")) if p and Path(p).is_file()), None)
    exe = os.environ.get("JAVA") or (str(java) if java.is_file() else shutil.which("java"))
    if not exe or not jar:
        print("[SKIP] TLC requires java and tla2tools.jar")
        return
    with TemporaryDirectory(dir=HERE) as tmp:
        base = Path(tmp)
        shutil.copy(HERE / "SpecConstAnno.tla", base)
        cfg = (HERE / "SpecConstAnno.cfg").read_text()
        (base / "SpecConstAnno.cfg").write_text(cfg.replace("Fault = 0", f"Fault = {fault}"))
        cmd = [
            exe,
            "-XX:-UsePerfData",
            "-XX:+UseParallelGC",
            "-Xmx384m",
            f"-Djava.io.tmpdir={tmp}",
            f"-Duser.home={tmp}",
            "-cp",
            str(jar),
            "tlc2.TLC",
            "-workers",
            "1",
            "-config",
            "SpecConstAnno.cfg",
        ]
        if not fault:
            cmd.extend(["-dump", "graph"])
        p = subprocess.run(
            cmd + ["SpecConstAnno"],
            cwd=base,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=120,
        )
        if fault:
            message = "Invariant " + CONTROLS[fault] + " is violated"
            if not p.returncode or message not in p.stdout:
                raise AssertionError(p.stdout[-1800:])
            print(f"[TLC control] fault={fault} {message}")
        else:
            if p.returncode or "No error has been found" not in p.stdout:
                raise AssertionError(p.stdout[-1800:])
            actual = decode_dump(base / "graph.dump")
            if expected != actual:
                raise AssertionError(f"TLC/BFS differ at {next(iter(expected ^ actual))}")
            print(f"[TLC] Soundness + Completeness passed, all {len(actual)} states match BFS")


def main():
    states = bfs(0)
    print(f"[BFS] {len(states)} states, both verdicts in all 7 families, Soundness + Completeness passed")
    tlc(0, states)
    for fault, direction in CONTROLS.items():
        bfs(fault)
        print(f"[BFS control] fault={fault} caught {direction} violation")
        tlc(fault, None)


if __name__ == "__main__":
    main()
