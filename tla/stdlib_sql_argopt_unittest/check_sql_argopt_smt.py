#!/usr/bin/env python3
"""Symbolic, quantifier-free induction and counterexample checks. No DB or Cangjie.

Use the Z3 SMT-LIB interface so a system libz3 alone suffices. The alternative
backend uses the same formulas with the z3-solver Python package.
"""
import ctypes as ct

TIMEOUT = 15000


def solve(declarations, queries):
    try:
        import z3
    except ImportError:
        pass
    else:
        answers = []
        for q in queries:
            solver = z3.Solver()
            solver.set(timeout=TIMEOUT)
            solver.from_string(f"{declarations}\n(assert {q})")
            answers.append(str(solver.check()))
        return answers

    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ct.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Z3 required. Install libz3 or the z3-solver Python package.")
    ptr = ct.c_void_p
    lib.Z3_mk_config.restype = ptr
    lib.Z3_mk_context.argtypes = [ptr]
    lib.Z3_mk_context.restype = ptr
    lib.Z3_del_config.argtypes = lib.Z3_del_context.argtypes = [ptr]
    lib.Z3_del_config.restype = lib.Z3_del_context.restype = None
    lib.Z3_eval_smtlib2_string.argtypes = [ptr, ct.c_char_p]
    lib.Z3_eval_smtlib2_string.restype = ct.c_char_p
    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        script = f"(set-option :timeout {TIMEOUT})\n{declarations}\n"
        script += "".join(f"(push) (assert {q}) (check-sat) (pop)\n" for q in queries)
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode().split()
    finally:
        lib.Z3_del_context(ctx)


def check(title, declarations, proofs, controls):
    # A satisfiable antecedent prevents contradictory guards proving a theorem.
    queries, expected = [], []
    for label, guard, claim in proofs:
        queries.extend([guard, f"(and {guard} (not {claim}))"])
        expected.extend([(label + " satisfiable premise", "sat"), (label, "unsat")])
    for label, witness in controls:
        queries.append(witness)
        expected.append((label, "sat"))
    answers = solve(declarations, queries)
    if len(answers) != len(expected):
        raise RuntimeError(f"{title} Z3 output {answers}")
    for (label, want), got in zip(expected, answers):
        if got != want:
            raise AssertionError(f"{title} {label} expected {want}, got {got}")
    print(f"[PASS] Z3 {title} | {len(proofs)} UNSAT negations, "
          f"{len(controls)} SAT controls, all premises SAT")


def pool():
    # r reserved, h checked out, i idle. Count excludes a pending destructor.
    decl = """
    (declare-const cap Int) (declare-const lim Int)
    (declare-const r Int) (declare-const h Int) (declare-const i Int)
    (declare-const n Int) (declare-const fresh Int) (declare-const swept Bool)
    (define-fun inv ((nr Int) (nh Int) (ni Int) (nn Int) (clean Bool)) Bool
      (and (>= nr 0) (>= nh 0) (>= ni 0) (= nn (+ nr nh ni))
           (<= nn cap) (=> clean (<= ni lim))))
    (define-fun limits () Bool (and (> cap 0) (>= lim 0)))
    (define-fun pre () Bool (and limits (inv r h i n swept)))
    (define-fun keep () Int (ite (< fresh lim) fresh lim))
    """
    steps = [
        ("reserve", "(and (= i 0) (< n cap))", "(+ r 1) h i (+ n 1) swept"),
        ("create", "(> r 0)", "(- r 1) (+ h 1) i n swept"),
        ("constructor error", "(> r 0)", "(- r 1) h i (- n 1) swept"),
        ("checkout", "(> i 0)", "r (+ h 1) (- i 1) n swept"),
        ("enqueue", "(> h 0)", "r (- h 1) (+ i 1) n false"),
        ("discard", "(> h 0)", "r (- h 1) i (- n 1) swept"),
        ("drain", "true", "r h 0 (- n i) true"),
        ("sweep", "(and (<= 0 fresh) (<= fresh i))", "r h keep (+ (- n i) keep) true"),
    ]
    proofs = [("base", "limits", "(inv 0 0 0 0 true)")]
    proofs += [(name, f"(and pre {guard})", f"(inv {post})") for name, guard, post in steps]
    # Derive the min used above from appendLegalIdleEntry, starting at 0.
    proofs += [("first survivor", "(and limits (= fresh 0))", "(= keep 0)"),
               ("one more fresh entry", "(and limits (>= fresh 0))",
                """(= (ite (>= keep lim) keep (+ keep 1))
                      (ite (< (+ fresh 1) lim) (+ fresh 1) lim))""")]
    check("pool max-open and post-sweep max-idle", decl, proofs, [
        ("unguarded reservation", "(and pre (= i 0) (> (+ n 1) cap))"),
        ("off-by-one trim", "(and pre (> i lim) (= fresh lim) (> (+ keep 1) lim))"),
        ("actual pre-sweep excess", "(and pre swept (> h 0) (> lim 0) (> (+ i 1) lim))")
    ])


def transaction():
    # Independent success bits within a transaction epoch. A savepoint
    # rollback leaves the transaction pending. Driver failures can stutter.
    decl = """
    (declare-const active Bool) (declare-const saved Bool)
    (declare-const c Bool) (declare-const r Bool)
    (define-fun inv ((a Bool) (s Bool) (x Bool) (y Bool)) Bool
      (and (=> s a) (=> a (not (or x y))) (not (and x y))))
    (define-fun pre () Bool (inv active saved c r))
    """
    check("transaction epoch commit/rollback exclusivity", decl, [
        ("initial", "true", "(inv false false false false)"),
        ("begin", "(and pre (not active))", "(inv true false false false)"),
        ("save", "(and pre active)", "(inv active true c r)"),
        ("rollback to savepoint / release", "(and pre saved)", "(inv active false c r)"),
        ("commit", "(and pre active)", "(inv false false true r)"),
        ("rollback", "(and pre active)", "(inv false false c true)"),
    ], [("late rollback", "(and pre c (not (inv false false c true)))")])


def option_table():
    # Interned name IDs identify equal strings across both tables. An arbitrary
    # probe k lifts this local invariant to the entire map. 0 means absent.
    decl = """
    (declare-const S (Array Int Int)) (declare-const L (Array Int Int))
    (declare-const s Int) (declare-const l Int) (declare-const k Int)
    (declare-const id Int) (declare-const short Bool) (declare-const long Bool)
    (declare-const oneByte Bool)
    (define-fun compatible ((x Int) (y Int)) Bool (or (= x 0) (= y 0) (= x y)))
    (define-fun pre () Bool
      (and (distinct id 0) (or short long) (compatible (select S k) (select L k))))
    (define-fun allowed () Bool
      (and (=> short (and (= (select S s) 0) (= (select L s) 0)))
           (=> long (and (= (select L l) 0) (=> oneByte (= (select S l) 0))))))
    (define-fun updatedS () (Array Int Int) (ite short (store S s id) S))
    (define-fun updatedL () (Array Int Int) (ite long (store L l id) L))
    (define-fun coherent () Bool (compatible (select updatedS k) (select updatedL k)))
    (declare-const values (Array Int Int)) (declare-const v Int)
    (declare-const byShort Bool)
    (define-fun written () (Array Int Int)
      (ite byShort (store (store values s v) l v) (store (store values l v) s v)))
    """
    check("argopt spec tables and Full aliases", decl, [
        ("empty", "true", "(compatible 0 0)"),
        ("ASCII registration", "(and pre allowed oneByte)", "coherent"),
        ("long name distinct from every short", "(and pre long allowed (= (select S l) 0))",
         "coherent"),
        ("all short names", "(and pre short (not long) allowed)", "coherent"),
        ("reject cross-table duplicate", "(and pre long oneByte (distinct (select S l) 0))",
         "(not allowed)"),
        ("atomic Full registration", "(and pre short long allowed)",
         "(and (= (select updatedS s) id) (= (select updatedL l) id))"),
        ("last write wins", "true", "(and (= (select written s) v) (= (select written l) v))"),
        ("other keys preserved", "(and (distinct k s) (distinct k l))",
         "(= (select written k) (select values k))")
    ], [("multibyte long after short",
         "(and pre allowed long (not short) (not oneByte) (= k l) (not coherent))")])


def prefix():
    decl = """
    (declare-const token String) (declare-const ended Bool)
    (declare-const longs (Array String Bool))
    (define-fun dash () Bool (str.prefixof "-" token))
    (define-fun two () Bool (str.prefixof "--" token))
    (define-fun stop () Bool (and (not ended) (= token "--")))
    (define-fun option () Bool (and (not ended) dash (not stop)))
    (define-fun positional () Bool (or ended (not dash)))
    (define-fun skip () Int (ite two 2 1))
    (define-fun body () String (str.substr token skip (- (str.len token) skip)))
    (define-fun split () Int (str.indexof body "=" 0))
    (define-fun key () String (ite (< split 0) body (str.substr body 0 split)))
    (define-fun asShort () Bool
      (and option (distinct body "") (not two) (not (select longs key))))
    (declare-const required Bool) (declare-const attached Bool)
    (declare-const pos Int) (declare-const size Int)
    (define-fun take () Bool (and required (not attached)))
    (define-fun missing () Bool (and take (>= (+ pos 1) size)))
    (define-fun after () Int (+ pos (ite take 2 1)))
    (declare-const flags (Array Int Bool)) (declare-const p Int)
    (declare-const j Int)
    (define-fun advance () Int (ite (select flags p) (+ p 1) p))
    """
    check("argopt prefix, bundle scan and value consumption", decl, [
        ("exclusive dispatch", "true",
         "(= 1 (+ (ite positional 1 0) (ite stop 1 0) (ite option 1 0)))"),
        ("end sticky", "ended", "(and positional (not option) (not stop))"),
        ("strip exactly one or two", "option",
         '(= token (str.++ (ite two "--" "-") body))'),
        ("bare dash empty name", '(< 0 (str.len token))',
         '(=> option (= (= body "") (= token "-")))'),
        ("no equals uses entire key", "(and option (< split 0))", "(= key body)"),
        ("attached value boundary", "(and option (>= split 0))",
         '(and (= (str.len key) split) (< split (str.len body)))'),
        ("double dash never falls back", "(and option two)", "(not asShort)"),
        ("exact long precedes bundle", "(and option (select longs key))", "(not asShort)"),
        ("consume following token only when required",
         "(and (<= 0 pos) (< pos size) (not missing))",
         "(= (= after (+ pos 1)) (or attached (not required)))"),
        ("cursor progress", "(and (<= 0 pos) (< pos size) (not missing))",
         "(and (< pos after) (<= after size))"),
        ("missing argument", "(and required (not attached) (= size (+ pos 1)))", "missing"),
        ("prefix extension", """(and (<= 0 p) (< p size) (<= 0 j) (< j size)
                                     (=> (< j p) (select flags j)))""",
         """(and (<= p advance) (<= advance size)
                 (=> (< j advance) (select flags j))
                 (=> (= advance p) (not (select flags p))))""")
    ], [("overconsume optional", "(and (not required) (= pos 0) (= size 1) (> (+ pos 2) size))"),
        ("drop double-dash guard", '(and option two (not (select longs key)) (distinct body ""))')])


def main():
    print(f"Z3 timeout={TIMEOUT} ms per query")
    pool()
    transaction()
    option_table()
    prefix()


if __name__ == "__main__":
    main()
