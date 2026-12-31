#!/usr/bin/env python3
"""Check the negations of the algorithm lemmas using Z3's SMT-LIB interface."""
import ctypes as ct
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True


def solve(script):
    try:
        import z3
    except ImportError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ct.CDLL(name)
            break
        except OSError:
            continue
    else:
        if not shutil.which("z3"):
            raise RuntimeError("Z3 required (libz3, z3-solver or z3)")
        return subprocess.run(["z3", "-in"], input=script, text=True, check=True,
                              stdout=subprocess.PIPE).stdout
    ptr = ct.c_void_p
    for fn, args, result in (
        (lib.Z3_mk_config, [], ptr), (lib.Z3_del_config, [ptr], None),
        (lib.Z3_mk_context, [ptr], ptr), (lib.Z3_del_context, [ptr], None),
        (lib.Z3_eval_smtlib2_string, [ptr, ct.c_char_p], ct.c_char_p)
    ):
        fn.argtypes, fn.restype = args, result
    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


def prove(label, declarations, premise, conclusion, mutant=None):
    # Check satisfiability of the domain first. Unknown/timeout always fails.
    query = f"""(set-option :timeout 15000)
{declarations}
(assert {premise})
(check-sat)
(push)
(assert (not {conclusion}))
(check-sat)
(pop)
"""
    expected = ["sat", "unsat"]
    if mutant:
        query += f"(assert (not {mutant}))\n(check-sat)\n"
        expected.append("sat")
    actual = solve(query).split()
    if actual != expected:
        raise AssertionError(f"{label} expected {expected}, got {actual}")
    print("[PASS] Z3 " + label + (" (mutant SAT)" if mutant else ""))


def ints(names):
    return "\n".join(f"(declare-const {x} Int)" for x in names.split())


def sampling():
    # m = type.Max for any signed or unsigned overload. Reject negatives
    # before mapping. Only proof-side quantities (like t+1) need wider Int.
    defs = ints("m u") + """
(define-fun r () Int (mod m u))
(define-fun t () Int (- m (mod (+ r 1) u)))
(define-fun blocks () Int (+ (div m u) (ite (= (+ r 1) u) 1 0)))
"""
    prove("inclusive rejection threshold, all 1 <= upper <= Max", defs,
          "(and (<= 1 u) (<= u m))",
          """(and (<= 1 (+ r 1)) (<= (+ r 1) m) (<= 0 t) (<= t m)
                  (> blocks 0) (= (+ t 1) (* blocks u)) (< (- m t) u))""",
          "(= t (* blocks u))")
    # Bijection [0,blocks) x [0,u) <-> [0,t]. The Euclidean
    # decomposition is unique, so every residue has exactly blocks draws.
    prove("accepted draw iff quotient is in range", ints("x u blocks"),
          "(and (> u 0) (> blocks 0))",
          """(and (<= 0 (mod x u)) (< (mod x u) u)
                  (= x (+ (* (div x u) u) (mod x u)))
                  (= (and (<= 0 x) (< x (* blocks u)))
                     (and (<= 0 (div x u)) (< (div x u) blocks))))""")
    prove("every block supplies each residue once", ints("u blocks k a") + """
(define-fun x () Int (+ (* k u) a))""",
          "(and (> u 0) (<= 0 k) (< k blocks) (<= 0 a) (< a u))",
          """(and (<= 0 x) (< x (* blocks u)) (= (div x u) k) (= (mod x u) a))""")


def random_state():
    prove("MT19937-64 raw/cache separation and in-place wrap", ints("i") + """
(define-fun s () Int (+ 312 i))
(define-fun adj () Int (ite (= i 311) 312 (+ s 1)))
(define-fun tap () Int (ite (< i 156) (+ s 156)
                           (ite (< i 311) (- s 156) 467)))""",
          "(and (<= 0 i) (< i 312))",
          """(and (< i 312) (<= 312 s) (< s 624)
                  (= adj (+ 312 (mod (+ i 1) 312)))
                  (= tap (+ 312 (mod (+ i 156) 312)))
                  (= (< tap s) (>= i 156)) (= (< adj s) (= i 311)))""")
    prove("MT word splice and wrapping matrix selection", """
(declare-const a (_ BitVec 64))
(declare-const b (_ BitVec 64))
(declare-const tap (_ BitVec 64))
(define-fun mat () (_ BitVec 64) #xb5026f5aa96619e9)
(define-fun y () (_ BitVec 64)
 (bvor (bvand a #xffffffff80000000) (bvand b #x000000007fffffff)))
(define-fun ref () (_ BitVec 64) (concat ((_ extract 63 31) a) ((_ extract 30 0) b)))
(define-fun w () (_ BitVec 64)
 (bvxor tap (bvlshr y (_ bv1 64)) (bvand (bvneg (bvand y (_ bv1 64))) mat)))""",
          "true", """(= w (bvxor tap (bvlshr ref (_ bv1 64))
                     (ite (= ((_ extract 0 0) b) #b1) mat (_ bv0 64))))""")
    for bits, exp, p, mask in [(16, 5, 11, 0x7ff), (32, 8, 24, 0xffffff),
                               (64, 11, 53, 0x1fffffffffffff)]:
        # Exact dyadics. A p-bit numerator fits in the significand, and
        # -p is no smaller than the minimum normal binary exponent.
        prove(f"Float{bits} low {p} bits mapped into [0,1)", f"""
(declare-const word (_ BitVec 64))
(define-fun num () (_ BitVec 64) (bvand word (_ bv{mask} 64)))
(define-fun value () Real (/ (to_real (bv2int num)) {1 << p}.0))""",
              "true", f"""(and (<= 0.0 value) (< value 1.0)
                (bvult num (_ bv{1 << p} 64)) (<= {p} {(1 << (exp-1))-2}))""")


def matcher():
    prove("GlobalCacheIndex and lock stripe bounds", """
(declare-const hash (_ BitVec 32))
(define-fun slot () (_ BitVec 32)
 (bvurem (bvxor hash (bvlshr hash (_ bv16 32))) (_ bv64 32)))
(define-fun stripe () (_ BitVec 32) (bvurem slot (_ bv8 32)))""",
          "true", "(and (bvult slot (_ bv64 32)) (bvult stripe (_ bv8 32)))")

    # Well-formed spans, representable size+1, and utf skip bounded by
    # the subject. PCRE2_UNSET is normalized to n+1 for the rank.
    prove("UTF continuation loop decreases remaining bytes", ints("j n"),
          "(and (<= 0 j) (< j n))",
          "(and (<= (+ j 1) n) (< (- n (+ j 1)) (- n j)))")
    prove("zero-width, EOF and consuming match decrease rank", ints("cur a b n skip") + """
(define-fun next () Int (ite (= a b) (+ b 1 skip) b))
(define-fun native () Int (ite (and (= a b) (= b n)) (- 1) next))
(define-fun rank ((p Int)) Int (- (+ n 1) p))""",
          """(and (<= 0 cur) (<= cur a) (<= a b) (<= b n) (< n 9223372036854775807)
                  (<= 0 skip) (ite (< b n) (< skip (- n b)) (= skip 0)))""",
          """(and (<= 0 (rank next)) (< (rank next) (rank cur))
                  (= (= native (- 1)) (= next (+ n 1)))
                  (=> (distinct native (- 1)) (and (< cur native) (<= native n))))""",
          "(< (rank b) (rank cur))")
    prove("MatchData numeric group and pair offsets", ints("rc g") + """
(declare-const positions Bool)
(define-fun read () Bool
 (and (distinct g 0) (not (and (not positions) (> rc 1) (> g 0)))
      (not (or (< g 0) (>= g rc)))))""",
          "(>= rc 1)",
          """(and (= read (and positions (<= 1 g) (<= g (- rc 1))))
              (=> read (< (+ (* 2 g) 1) (ite (<= rc 64) 128 (* 2 rc)))))""")


def pool():
    prove("thread mask selects one of 64 shards", """
(declare-const id (_ BitVec 64))
(define-fun shard () (_ BitVec 64) (bvand id (_ bv63 64)))""",
          "true", """(and (bvult shard (_ bv64 64)) (= shard (bvurem id (_ bv64 64))))""",
          "(bvult (bvand id (_ bv127 64)) (_ bv64 64))")
    # The 128 bound applies to fast slots only. Overflow is a linked queue.
    prove("two slots per shard, injective indices, fast capacity", ints("s t i j") + """
(define-fun slot ((a Int) (b Int)) Int (+ (* 2 a) b))""",
          """(and (<= 0 s) (< s 64) (<= 0 t) (< t 64)
                  (<= 0 i) (< i 2) (<= 0 j) (< j 2))""",
          """(and (<= 0 (slot s i)) (< (slot s i) 128)
                  (= (= (slot s i) (slot t j)) (and (= s t) (= i j)))
                  (= (div (slot s i) 2) s) (= (mod (slot s i) 2) i))""")

    # Induct on a prefix of the shard array. Each of the two slots holds
    # at most one payload even while publishing or reclaiming.
    prove("adding a shard preserves the fast occupancy bound", ints("n used a b"),
          """(and (<= 0 n) (< n 64) (<= 0 used) (<= used (* 2 n))
                  (<= 0 a 1) (<= 0 b 1))""",
          """(and (<= 0 (+ used a b)) (<= (+ used a b) (* 2 (+ n 1)))
                  (<= (+ used a b) 128))""")


if __name__ == "__main__":
    sampling()
    random_state()
    matcher()
    pool()
