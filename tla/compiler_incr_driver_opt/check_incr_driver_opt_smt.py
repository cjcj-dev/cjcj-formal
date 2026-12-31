#!/usr/bin/env python3
"""Counterexample queries over symbolic input domains. Run directly with Python 3.
Uses SMT-LIB with the system Z3 library, z3 CLI or z3-solver. No compiler I/O.
"""
import ctypes as C
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
TIMEOUT = 15000
HERE = Path(__file__).resolve().parent


def solve(script):
    # Use the stable C API on installations with libz3 but no Python bindings.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = C.CDLL(name)
            break
        except OSError:
            continue
    else:
        if shutil.which("z3"):
            return subprocess.run(["z3", "-in", "-smt2"], input=script, text=True,
                                  capture_output=True, check=True, timeout=120).stdout.split()
        import z3
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script).split()
    ptr = C.c_void_p
    lib.Z3_mk_config.restype = lib.Z3_mk_context.restype = ptr
    lib.Z3_mk_context.argtypes = lib.Z3_del_config.argtypes = lib.Z3_del_context.argtypes = [ptr]
    lib.Z3_del_config.restype = lib.Z3_del_context.restype = None
    lib.Z3_eval_smtlib2_string.argtypes = [ptr, C.c_char_p]
    lib.Z3_eval_smtlib2_string.restype = C.c_char_p
    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode().split()
    finally:
        lib.Z3_del_context(ctx)


def check(title, defs, queries):
    script = [f"(set-option :timeout {TIMEOUT})", defs]
    for _, formula, _ in queries:
        script.append(f"(push) (assert {formula}) (check-sat) (pop)")
    results = solve("\n".join(script))
    if len(results) != len(queries):
        raise RuntimeError(f"{title}: unexpected Z3 output {results}")
    for (name, _, expected), result in zip(queries, results):
        if result != expected:
            raise RuntimeError(f"{title} / {name}: expected {expected}, got {result}")
        print(f"[{'NEG' if expected == 'sat' else 'PASS'}] Z3 {title} / {name} = {result}")


def bools(names):
    return "\n".join(f"(declare-const {n} Bool)" for n in names.split())


def either(items):
    return "(or " + " ".join(items) + ")"


def invalidation(n=6):
    # Vertices are (raw mangle, API/body) events. E includes arbitrary cycles,
    # self edges, promotions and optimizer effects. Each closure round reads
    # the previous round only. A closed superset of all seeds contains every
    # finite path by induction, regardless of the length of a cyclic walk.
    v = range(n)
    d = [bools("rollback " + " ".join(f"s{i}" for i in v)),
         bools(" ".join(f"cache{i}" for i in range(n // 2)))]
    d += [bools(" ".join(f"e{i}_{j}" for j in v)) for i in v]
    for i in v:
        d.append(f"(define-fun r0_{i} () Bool s{i})")
    for k in range(1, n):
        for j in v:
            arrivals = either(f"(and r{k-1}_{i} e{i}_{j})" for i in v)
            d.append(f"(define-fun r{k}_{j} () Bool (or r{k-1}_{j} {arrivals}))")
    def missing(k):
        # Check both seed inclusion and outgoing-edge closure at quiescence.
        return either(f"(and (not r{k}_{j}) (or s{j} (and r{k}_{i} e{i}_{j})))"
                      for i in v for j in v)

    # Independent specification: existentially select a path of length <= n-1.
    # Stuttering pads shorter paths. Reuse is per declaration, so processing
    # either the API or body event is sufficient to disallow a cache hit.
    d += [f"(declare-const p{k} Int)" for k in v]
    d.append("(assert " + either(f"(and (= p0 {i}) s{i})" for i in v) + ")")
    for k in range(1, n):
        step = either(f"(and (= p{k-1} {i}) (= p{k} {j}) e{i}_{j})"
                      for i in v for j in v)
        d.append(f"(assert (or (= p{k} p{k-1}) {step}))")
    def stale(k):
        return either(f"(and (not rollback) (= p{n-1} {i}) cache{i//2} "
                      f"(not r{k}_{i}) (not r{k}_{i^1}))" for i in v)
    # With no seeds a missing seed/edge is impossible. The path constraints
    # only require some seed, and permit a constant path from any such seed.
    check("invalidation", "\n".join(d), [
        ("seed inclusion and fixed point on arbitrary six-event graphs", missing(n-1), "unsat"),
        ("reachable stale cached declaration", stale(n-1), "unsat"),
        ("mutant stops after direct users", stale(1), "sat"),
    ])

    # Arbitrary event set. The invariant records that all seeds are known
    # and all users of a processed event are known. A Visit processes u,
    # removes u from todo, and adds only unprocessed users to todo.
    boundary = """
    (declare-sort Event 0)
    (declare-const x Event) (declare-const y Event) (declare-const u Event)
    (declare-fun edge (Event Event) Bool) (declare-fun seed (Event) Bool)
    (declare-fun done (Event) Bool) (declare-fun todo (Event) Bool)
    (define-fun known ((a Event)) Bool (or (done a) (todo a)))
    (define-fun done2 ((a Event)) Bool (or (done a) (= a u)))
    (define-fun todo2 ((a Event)) Bool
        (and (not (done2 a)) (or (todo a) (edge u a))))
    (define-fun known2 ((a Event)) Bool (or (done2 a) (todo2 a)))
    (define-fun inv ((sx Bool) (dx Bool) (sy Bool)) Bool
        (and (=> (seed x) sx) (=> (and dx (edge x y)) sy)))
    (define-fun active () Bool
        (and (todo u) (not (done u)) (inv (known x) (done x) (known y))))
    (define-fun terminal () Bool
        (and (not (todo x)) (not (todo y)) (inv (known x) (done x) (known y))))
    """
    check("worklist", boundary, [
        ("initial queue contains seeds", "(not (inv (seed x) false (seed y)))", "unsat"),
        ("monotone discovery and processed-edge induction",
         """(and active (or (and (known x) (not (known2 x)))
                (not (inv (known2 x) (done2 x) (known2 y)))))""", "unsat"),
        # At termination a path starts in done and every further edge stays
        # in done. Induction on path length gives all reachable events.
        ("terminal path base", "(and terminal (seed x) (not (done x)))", "unsat"),
        ("terminal path step",
         "(and terminal (done x) (edge x y) (not (done y)))", "unsat"),
        ("mutant marks without enqueue", "(and active (done2 x) (edge x y) (not (known y)))", "sat")
    ])


def driver():
    # Stage graph for two independent partitions. Guards select normal,
    # reused-object, reused-BC, early stop, archive, and link paths.
    defs = bools("early lto hit staticlib native obj") + """
    (define-fun backend () Bool (not early))
    (define-fun opt () Bool (and backend (or lto (not hit))))
    (define-fun llc () Bool (and opt (not lto)))
    (define-fun finish () Bool (and backend (or (not staticlib) (not lto) native)))
    (assert (=> native (and lto staticlib)))
    (assert (=> obj (and (not lto) (not staticlib))))
    """
    edges = [("parse", "front", "true"), ("front", "select", "backend"),
             ("front", "commit", "early"), ("select", "emit", "(and finish (not opt))"),
             ("nativeLTO", "emit", "(and backend native)"),
             ("emit", "commit", "finish")]
    for i in (1, 2):
        edges += [("select", f"opt{i}", "opt"), (f"opt{i}", f"llc{i}", "llc"),
                  (f"llc{i}", "emit", "(and llc finish)"),
                  (f"opt{i}", "nativeLTO", "(and opt native)"),
                  (f"opt{i}", "emit", "(and opt lto finish (not native))"),
                  (f"opt{i}", "commit", "(and opt (not finish))")]
    nodes = sorted({x for a, b, _ in edges for x in (a, b)})
    defs += bools(" ".join("in_" + x for x in nodes))

    def cycle(arcs):
        # A finite graph contains a cycle iff a nonempty induced subgraph
        # exists in which every vertex has at least one incoming edge.
        clauses = [either("in_" + x for x in nodes)]
        for x in nodes:
            pred = [f"(and in_{a} {g})" for a, b, g in arcs if b == x]
            clauses.append(f"(=> in_{x} {either(pred) if pred else 'false'})")
        return "(and " + " ".join(clauses) + ")"

    check("driver DAG", defs, [
        ("directed cycle", cycle(edges), "unsat"),
        ("mutant link back to opt", cycle(edges + [("emit", "opt1", "finish")]), "sat"),
    ])


def options():
    # os: Linux x64, Linux arm64, Windows, Darwin, iOS, WASIp2, WASIp3,
    # JS, OHOS arm64, Android arm64, WASIp1. out: exe/static/dylib/obj/cjo/chir.
    # lto: off/full/thin. san: off/address/thread/hwaddress. fmt: auto/BC/native.
    # opt: 0/1/2/3/s/z. ct: default/exe/static/dylib. CLI passes the last
    # scalar value, preserving explicit-output provenance separately.
    ranges = dict(os=10, out=5, lto=2, san=3, fmt=2, opt=5, ct=3)
    defs = "\n".join(f"(declare-const {x} Int) (assert (and (<= 0 {x}) (<= {x} {m})))"
                     for x, m in ranges.items())
    defs += bools("""llvm validTarget experimental macro explicit coverage incr discardEH
        runtime wpd obf obfAll staticLink dyStd srpath rrpath badRoot asyncFlag threads
        foreignBC disableBackend""")
    defs += """
    (assert (=> (not explicit) (= out 0)))
    (define-fun linux () Bool (or (= os 0) (= os 1) (= os 8) (= os 9)))
    (define-fun armLinux () Bool (or (= os 1) (= os 8) (= os 9)))
    (define-fun component () Bool (or (= os 5) (= os 6)))
    (define-fun wasm () Bool (or component (= os 7) (= os 10)))
    (define-fun mode ((m Int)) Int (ite macro 2 m))
    (define-fun level ((l Int)) Int (ite coverage 0 l))
    (define-fun backend ((l Int)) Int (ite disableBackend 0 (level l)))
    (define-fun target ((c Int) (m Int)) Int
        (ite (= m 3) (ite (= c 0) 1 c) 0))
    (define-fun staticOK ((b Bool) (m Int)) Bool
        (and b (= m 0) (not wasm) (not (= os 8))))
    (define-fun asyncN ((b Bool)) Bool (or b (= os 6)))
    (define-fun asyncMutant ((b Bool)) Bool (ite (= os 6) (not b) b))
    (define-fun obfN ((b Bool)) Bool (or b obfAll))
    (define-fun m () Int (mode out))
    (define-fun l () Int (level opt))
    (define-fun c () Int (target ct m))
    (define-fun st () Bool (staticOK staticLink m))
    (define-fun idempotent () Bool
      (and (= (mode m) m) (= (level l) l) (= (backend (backend opt)) (backend opt))
           (= (target c (mode m)) c) (= (staticOK st (mode m)) st)
           (= (asyncN (asyncN asyncFlag)) (asyncN asyncFlag))
           (= (obfN (obfN obf)) (obfN obf))))
    (define-fun hasLTO () Bool (> lto 0))
    (define-fun sanitized () Bool (> san 0))
    ; Acceptance gates expressed as legal combinations after normalization.
    (define-fun allowed ((checkHW Bool) (effectiveObf Bool)) Bool
      (and llvm validTarget
        (=> macro (not explicit))
        (=> (>= m 4) experimental) (=> (= m 4) (not incr))
        (=> threads (or (= os 7) (= os 10)))
        (=> asyncFlag (= os 6)) (=> component (not badRoot))
        (=> sanitized (and linux runtime (not hasLTO) (not discardEH) (not macro)))
        (=> (and checkHW (= san 3)) armLinux)
        (=> srpath (and sanitized (not rrpath)))
        (=> hasLTO (and (not (= os 2)) (not (= os 3))
                  (=> (= os 4) (and experimental (not effectiveObf)))
                  (not (= m 3)) (< l 4)
                  (=> (and (= m 1) foreignBC) (= fmt 2))))
        (=> (> fmt 0) (and (= os 4) hasLTO (= m 1)))
        (=> wpd (= lto 2)) (=> st (not dyStd))))
    ; Separate forbidden-pair specification on raw fields. No calls to the
    ; normalizer or allowed(). Size optimization is cleared before LTO checks.
    (define-fun conflict () Bool
      (or (not llvm) (not validTarget) (and macro explicit)
          (and (or (= out 4) (= out 5)) (not experimental))
          (and (= out 4) incr)
          (and threads (not (= os 7)) (not (= os 10)))
          (and asyncFlag (not (= os 6))) (and badRoot (or (= os 5) (= os 6)))
          (and (> san 0) (or (not runtime) (> lto 0) discardEH macro
              (and (>= os 2) (not (= os 8)) (not (= os 9)))))
          (and (= san 3) (= os 0))
          (and srpath (or (= san 0) rrpath))
          (and (> lto 0) (or (= os 2) (= os 3) (= out 3)
              (and (= os 4) (or (not experimental) obf obfAll))
              (and (= out 1) foreignBC (not (= fmt 2)))
              (and (not coverage) (or (= opt 4) (= opt 5)))))
          (and (not (= fmt 0)) (or (= lto 0) (not (= os 4)) (not (= out 1))))
          (and wpd (< lto 2))
          (and staticLink dyStd (not macro) (= out 0) (or (< os 5) (= os 9)))))
    (define-fun accept () Bool (allowed true (obfN obf)))
    """
    check("options", defs, [
        ("normalization changes on second pass", "(not idempotent)", "unsat"),
        ("missed conflict", "(and conflict accept)", "unsat"),
        ("spurious conflict", "(and (not conflict) (not accept))", "unsat"),
        ("mutant omits HWASan architecture", "(and conflict (allowed false (obfN obf)))", "sat"),
        ("pre-expansion iOS obfuscation check", "(and conflict (allowed true obf))", "sat"),
        ("mutant toggles normalized async", "(distinct (asyncMutant (asyncMutant asyncFlag)) (asyncMutant asyncFlag))", "sat"),
    ])


def main():
    os.environ["TMPDIR"] = str(HERE)
    print(f"[Z3] timeout={TIMEOUT} ms per query")
    invalidation()
    driver()
    options()


if __name__ == "__main__":
    main()
