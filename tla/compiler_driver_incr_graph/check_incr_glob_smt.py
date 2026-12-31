#!/usr/bin/env python3
"""SMT-LIB obligations for affected events, staged publication, globs and triples."""
import ctypes
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
TIMEOUT = 15000


def solve(script):
    if shutil.which("z3"):
        return subprocess.run(["z3", "-in", "-smt2"], input=script, text=True,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ImportError:
        pass
    else:
        context = z3.Context()
        return z3.Z3_eval_smtlib2_string(context.ref(), script)
    # The minimal build image has the shared library without the CLI or z3py.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Z3 required (libz3, z3-solver or z3)")
    ptr, string = ctypes.c_void_p, ctypes.c_char_p
    for fn, args, result in (
        (lib.Z3_mk_config, [], ptr), (lib.Z3_del_config, [ptr], None),
        (lib.Z3_mk_context, [ptr], ptr), (lib.Z3_del_context, [ptr], None),
        (lib.Z3_eval_smtlib2_string, [ptr, string], string),
    ):
        fn.argtypes, fn.restype = args, result
    config = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(config)
    lib.Z3_del_config(config)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


def prove(name, definitions, premise, claim, mutant):
    # A satisfiable premise prevents vacuity. Reuse it for the negative control.
    script = f"""
(set-option :timeout {TIMEOUT})
{definitions}
(assert {premise})
(check-sat)
(push)
(assert (not {claim}))
(check-sat)
(pop)
(assert (not {mutant}))
(check-sat)
"""
    result = solve(script).split()
    if result != ["sat", "unsat", "sat"]:
        raise AssertionError(f"{name}: premise, counterexample, mutant got {result}")
    print(f"[PASS] Z3 {name} UNSAT  [NEG] mutant SAT")


def conjunction(items):
    return "(and " + " ".join(items) + ")"


def disjunction(items):
    return "(or " + " ".join(items) + ")"


def invalidation(n=5):
    # A vertex is a (declaration, API/body) event. This includes every typed
    # graph on n events, all cycles, self loops, disconnected nodes and seed sets.
    nodes = range(n)
    defs = []

    def boolean(key, rhs=None):
        if rhs is None:
            defs.append(f"(declare-const {key} Bool)")
        else:
            defs.append(f"(define-fun {key} () Bool {rhs})")
        return key

    seed = [boolean(f"s{i}") for i in nodes]
    edges = [[boolean(f"e{i}_{j}") for j in nodes] for i in nodes]
    # Independent oracle, Warshall with reflexive diagonal.
    reach = [["true" if i == j else edges[i][j] for j in nodes] for i in nodes]
    for k in nodes:
        reach = [[boolean(f"r{k}_{i}_{j}",
                          f"(or {reach[i][j]} (and {reach[i][k]} {reach[k][j]}))")
                  for j in nodes] for i in nodes]
    expected = [disjunction(f"(and {seed[i]} {reach[i][j]})" for i in nodes) for j in nodes]

    # Process only fresh events, up to the maximum simple path length.
    seen = front = seed
    for k in range(1, n):
        incoming = [disjunction(f"(and {front[i]} {edges[i][j]})" for i in nodes)
                    for j in nodes]
        front = [boolean(f"f{k}_{j}", f"(and (not {seen[j]}) {incoming[j]})") for j in nodes]
        seen = [boolean(f"d{k}_{j}", f"(or {seen[j]} {front[j]})") for j in nodes]
        if k == 1:
            direct = seen

    def exact(result):
        return conjunction(f"(= {result[j]} {expected[j]})" for j in nodes)

    prove(f"transitive invalidation, arbitrary {n}-event graph", "\n".join(defs),
          "true", exact(seen), exact(direct))
    # General worklist invariant, instantiated at arbitrary vertices u,v.
    # Initially todo = seen = seeds, so the expanded set is empty. At
    # exhaustion seen contains the seeds and is closed under each edge.
    # Induction on path length then gives completeness on any finite graph.
    prove("worklist closure invariant under an arbitrary pop", """
(declare-sort Vertex 0)
(declare-const x Vertex)
(declare-const u Vertex)
(declare-const v Vertex)
(declare-fun edge (Vertex Vertex) Bool)
(declare-fun seen (Vertex) Bool)
(declare-fun todo (Vertex) Bool)
(define-fun discovered ((y Vertex)) Bool (or (seen y) (edge x y)))
(define-fun remaining ((y Vertex)) Bool (and (todo y) (distinct x y)))
(define-fun pending ((y Vertex)) Bool
  (or (remaining y) (and (edge x y) (not (seen y)))))
(define-fun invariant ((queued Bool)) Bool
  (and (=> (seen u) (discovered u))
       (=> queued (discovered u))
       (=> (and (discovered u) (not queued) (edge u v)) (discovered v))))
""", """(and (todo x) (seen x) (=> (todo u) (seen u))
             (=> (and (seen u) (not (todo u)) (edge u v)) (seen v)))""",
          "(invariant (pending u))", "(invariant (remaining u))")


def rollback():
    # One writer. AtomicReplaceFile either installs the complete digest or
    # leaves its target unchanged. 0 = absent, 1 = old, 2 = this invocation.
    defs = """
(declare-const old Bool)
(declare-const front Bool)
(declare-const removeOK Bool)
(declare-const codegen Bool)
(declare-const writeOK Bool)
(declare-const needBackend Bool)
(declare-const backend Bool)
(declare-const copies Bool)
(declare-const replaceOK Bool)
(define-fun initial () Int (ite old 1 0))
(define-fun invalidated () Bool (and front (or (not old) removeOK)))
(define-fun visible () Int (ite invalidated 0 initial))
(define-fun staged () Bool (and invalidated codegen writeOK))
(define-fun toolsOK () Bool (or (not needBackend) (and backend copies)))
(define-fun commit () Bool (and staged toolsOK))
(define-fun finish ((publish Bool)) Int (ite (and publish replaceOK) 2 visible))
(define-fun failed () Bool
  (or (not front) (and old (not removeOK)) (not codegen) (not writeOK)
      (and needBackend (or (not backend) (not copies))) (not replaceOK)))
(define-fun coherent ((after Int)) Bool
  (and (=> failed (= after (ite invalidated 0 initial)))
       (=> (not failed) (= after 2))
       (=> (= after 1) (and old (not invalidated)))
       (=> (= after 2) (and codegen writeOK toolsOK))))
"""
    prove(".cachedast rollback on compile/copy/replace error and commit on success",
          defs, "true", "(coherent (finish commit))", "(coherent (finish staged))")


def glob(bound=5):
    # Standalone apply-to contract. Full, case-sensitive match over symbols.
    # '*' (42) spans zero or more, '?' (63) one, including package dots.
    prove("glob termination by decreasing remaining lengths", """
(declare-const p Int) (declare-const s Int)
(declare-const star Bool) (declare-const skip Bool)
(define-fun dp () Int (ite (and star (not skip)) 0 1))
(define-fun ds () Int (ite (and star skip) 0 1))
(define-fun smaller ((a Int) (b Int)) Bool
  (and (>= (- p a) 0) (>= (- s b) 0) (< (+ (- p a) (- s b)) (+ p s))))
""", "(and (> p 0) (>= s 0) (or (> s 0) (and star skip)))",
          "(smaller dp ds)", "(smaller dp (ite star 0 ds))")

    # For an arbitrary preceding pattern, prior(k) says it matched k symbols.
    # Partition all legal splits into k=j (empty star) and k<j (consume one).
    # Together with the rank this justifies the star recurrence at any length.
    prove("glob star decomposition for unbounded prefixes", """
(declare-const j Int)
(declare-fun prior (Int) Bool)
(define-fun spec ((n Int)) Bool
  (exists ((k Int)) (and (<= 0 k n) (prior k))))
(define-fun consume () Bool (and (> j 0) (spec (- j 1))))
""", "(>= j 0)", "(= (spec j) (or (prior j) consume))", "(= (spec j) consume)")

    # Compare the two-way star recursion against enumeration of every split.
    # Check all prefix lengths simultaneously including both empty arguments.
    defs = [f"(declare-const {what}{i} Int)" for what in "ps" for i in range(1, bound+1)]
    for impl in ("dp", "spec", "bad"):
        for i in range(bound+1):
            for j in range(bound+1):
                if i == 0:
                    rhs = "true" if j == 0 else "false"
                else:
                    atom = (f"(and (or (= p{i} 63) (= p{i} s{j})) {impl}{i-1}_{j-1})"
                            if j else "false")
                    if impl == "spec":
                        star = disjunction(f"spec{i-1}_{k}" for k in range(j+1))
                    else:
                        zero = f"{impl}{i-1}_{j}" if impl == "dp" else "false"
                        star = f"(or {zero} {impl}{i}_{j-1})" if j else zero
                    rhs = f"(ite (= p{i} 42) {star} {atom})"
                defs.append(f"(define-fun {impl}{i}_{j} () Bool {rhs})")

    def agrees(impl):
        return conjunction(f"(= {impl}{i}_{j} spec{i}_{j})"
                           for i in range(bound+1) for j in range(bound+1))

    prove(f"apply-to glob equivalence, lengths 0..{bound}", "\n".join(defs),
          "true", agrees("dp"), agrees("bad"))


# SplitString("-") token algebra. Nil is a missing fourth token, not a
# trailing empty field. API suffixes stay attached to the system or environment
# token. iOS suffixes are opaque, nonempty, hyphen-free atoms indexed by Int.
# Canonicality and parsing are independent predicates. LLVM effective names,
# input aliases and the JS backend-only spelling are outside the bijection.
TRIPLES = """
(declare-datatypes () ((Word nil x86_64 aarch64 arm arm64 wasm32 unknown apple
    linux windows w64 darwin wasi wasip1 wasip2 wasip3 js gnu mingw32 ohos
    simulator (ios (suffix Int)) (android (api Int)))))
(declare-datatypes () ((Text (words (a Word) (b Word) (c Word) (d Word)))))
(declare-datatypes () ((Target invalid
    (target (arch Word) (vendor Word) (system Word) (env Word)))))
(define-fun native ((x Word)) Bool (or (= x x86_64) (= x aarch64) (= x arm)))
(define-fun component ((x Word)) Bool (or (= x wasi) (= x wasip2) (= x wasip3)))
(define-fun mobile ((x Word)) Bool
    (and ((_ is android) x) (<= 23 (api x)) (<= (api x) 10000)))
(define-fun iosVersion ((x Word)) Bool (and ((_ is ios) x) (> (suffix x) 0)))
(define-fun domain ((t Target)) Bool
 (and ((_ is target) t)
  (or (and (= (arch t) wasm32) (= (vendor t) unknown) (component (system t)) (= (env t) nil))
      (and (native (arch t)) (= (vendor t) apple)
        (or (and (= (system t) darwin) (= (env t) nil))
            (and (iosVersion (system t)) (or (= (env t) nil) (= (env t) simulator)))))
      (and (native (arch t)) (= (vendor t) unknown)
        (or (and (= (system t) linux) (or (= (env t) gnu) (= (env t) ohos) (mobile (env t))))
            (and (= (system t) windows) (= (env t) gnu)))))))
(define-fun canonical ((w Text)) Bool
 (or (and (= (a w) wasm32) (= (b w) unknown) (component (c w)) (= (d w) nil))
     (and (native (a w))
       (or (and (= (b w) apple)
             (or (and (= (c w) darwin) (= (d w) nil))
                 (and (iosVersion (c w)) (or (= (d w) nil) (= (d w) simulator)))))
           (and (= (d w) nil)
             (or (and (= (b w) windows) (= (c w) gnu))
                 (and (= (b w) linux) (or (= (c w) gnu) (= (c w) ohos) (mobile (c w))))))))))
(define-fun render ((t Target)) Text
 (ite (= (system t) js) (words wasm32 unknown unknown nil)
 (ite (component (system t)) (words (arch t) unknown (system t) nil)
 (ite (= (vendor t) apple) (words (arch t) apple (system t) (env t))
      (words (arch t) (system t) (env t) nil)))))
(define-fun parse ((w Text)) Target
 (let ((cpu (ite (= (a w) arm64) aarch64 (a w)))
       (sys (ite (= (d w) nil) (b w) (c w)))
       (abi (ite (= (d w) nil) (c w) (d w)))
       (wasmSys (ite (= (c w) nil) (b w) (c w))))
 (ite (= cpu wasm32)
   (ite (and (= (d w) nil) (or (= (c w) nil) (= (b w) unknown))
             (or (component wasmSys) (= wasmSys wasip1) (= wasmSys js)))
        (target wasm32 unknown (ite (= wasmSys wasip1) wasi wasmSys) nil) invalid)
 (ite (not (native cpu)) invalid
 (ite (and (= (b w) apple) (= (c w) darwin)) (target cpu apple darwin nil)
 (ite (and (= (b w) apple) ((_ is ios) (c w)) (or (= (d w) nil) (= (d w) simulator)))
      (target cpu apple (c w) (d w))
 (ite (and (or (= sys linux) (= sys windows) (= sys w64))
           (or (= abi gnu) (= abi mingw32) (= abi ohos) ((_ is android) abi)))
      (target cpu unknown (ite (= sys w64) windows sys) (ite (= abi mingw32) gnu abi))
      invalid)))))))
(declare-const t Target)
(declare-const w Text)
"""


def triples():
    prove("canonical target -> tokens -> target", TRIPLES, "(domain t)",
          "(and (canonical (render t)) (= (parse (render t)) t))",
          "(= (parse (words (arch t) (system t) (env t) nil)) t)")
    prove("canonical tokens -> target -> tokens", TRIPLES, "(canonical w)",
          "(and (domain (parse w)) (= (render (parse w)) w))",
          "(= (render (parse (words (a w) (b w) (c w) nil))) w)")
    # Concrete counterexamples to extending the bijection to all inputs.
    prove("Wasm aliases and JS spelling", TRIPLES, "true", """
(and (= (parse (words wasm32 wasi nil nil)) (target wasm32 unknown wasi nil))
     (= (parse (words wasm32 unknown wasip1 nil)) (target wasm32 unknown wasi nil))
     (= (parse (words wasm32 js nil nil)) (target wasm32 unknown js nil))
     (= (parse (render (target wasm32 unknown js nil))) invalid))""",
          "(= (parse (render (target wasm32 unknown js nil))) (target wasm32 unknown js nil))")


if __name__ == "__main__":
    print(f"[INFO] Z3 timeout={TIMEOUT} ms per check")
    invalidation()
    rollback()
    glob()
    triples()
