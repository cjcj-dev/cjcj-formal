#!/usr/bin/env python3
"""Inductive algorithm lemmas in SMT-LIB. Run with libz3 or z3-solver installed."""
import ctypes as ct
import sys
from pathlib import Path

sys.dont_write_bytecode = True
TIMEOUT = 15000
HI = 1 << 63
MAX = HI - 1
MOD = HI * 2


def load_z3():
    # Use the C API to avoid depending on a particular Python binding version.
    names = ["libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"]
    for base in [None] + [Path(p) / "z3" / "lib" for p in sys.path]:
        for name in names:
            try:
                lib = ct.CDLL(name if base is None else str(base / name))
            except OSError:
                continue
            ptr = ct.c_void_p
            for fn, out, args in [
                ("mk_config", ptr, []), ("del_config", None, [ptr]),
                ("mk_context", ptr, [ptr]), ("del_context", None, [ptr]),
                ("eval_smtlib2_string", ct.c_char_p, [ptr, ct.c_char_p]),
            ]:
                f = getattr(lib, "Z3_" + fn)
                f.argtypes, f.restype = args, out
            return lib
    raise RuntimeError("Z3 required (libz3 or z3-solver)")


class Checks:
    def __init__(self):
        self.z3 = load_z3()
        self.proofs = self.controls = 0

    def group(self, name, declarations, claims, controls=()):
        # Separate scopes, including failure on unknown, syntax errors and timeouts.
        queries = [f"(not {c})" for c in claims] + list(controls)
        script = f"(set-option :timeout {TIMEOUT})\n" + declarations + "\n"
        script += "\n".join(f"(push) (assert {q}) (check-sat) (pop)" for q in queries)
        cfg = self.z3.Z3_mk_config()
        ctx = self.z3.Z3_mk_context(cfg)
        self.z3.Z3_del_config(cfg)
        try:
            got = self.z3.Z3_eval_smtlib2_string(ctx, script.encode()).decode().splitlines()
        finally:
            self.z3.Z3_del_context(ctx)
        want = ["unsat"] * len(claims) + ["sat"] * len(controls)
        if got != want:
            for i, (actual, expected) in enumerate(zip(got, want)):
                if actual != expected:
                    raise AssertionError(f"{name} #{i+1}: {actual} expected {expected}: {queries[i]}")
            raise AssertionError((name, got))
        self.proofs += len(claims)
        self.controls += len(controls)
        print(f"[SMT] {name}: {len(claims)} UNSAT, {len(controls)} SAT witnesses", flush=True)


def decl(names, sort="Int"):
    return "\n".join(f"(declare-const {n} {sort})" for n in names.split())


def format_checks(z):
    # Two independent decompositions of one symbolic, arbitrarily long input.
    # f, w, p are exclusive ends of the flag, width and precision fields.
    # A valid parse obeys 'at' at every index. It suffices to instantiate
    # it at both parses' boundaries to rule out a first disagreement.
    positions = ("0", "f", "w", "p", "F", "W", "P")
    samples = " ".join(f"(at {i} f w p) (at {i} F W P)" for i in positions)
    z.group("unique flag/width/precision/suffix boundaries for arbitrary input length",
            decl("n f w p F W P") + decl("fl allowZero", "Bool") + """
        (declare-fun ch (Int) Int)
        (define-fun shape ((a Int) (b Int) (c Int)) Bool
          (and (<= 0 a 1) (<= a b c n) (distinct c (+ b 1)) (<= (- n c) 1)))
        (define-fun at ((i Int) (a Int) (b Int) (c Int)) Bool
          (let ((x (ch i)))
            (ite (>= i n) true
            (ite (< i a) (or (= x 45) (= x 43) (= x 35) (= x 48))
            (ite (< i b) (and (<= 48 x 57) (or allowZero (> i a) (> x 48)))
            (ite (< i c) (ite (= i b) (= x 46) (<= 48 x 57))
            (ite fl (or (= x 101) (= x 69) (= x 103) (= x 71))
                    (or (= x 98) (= x 66) (= x 111) (= x 79) (= x 120) (= x 88)))))))))
        (assert (and (shape f w p) (shape F W P)))
        (define-fun same () Bool (and (= f F) (= w W) (= p P)))"""
            + f"(assert (and {samples}))",
            ["(=> (not allowZero) same)"],
            ["(and allowZero (= n 1) (not same))",
             "(and (not allowZero) (= f 1) (= w 11) (= p 14) (= n 15))"])
    # Scanner states 0=start, 1=flag, 2=width, 3=dot, 4=precision,
    # 5=suffix, 6=reject. c=-1 is EOF. Each edge has a unique register
    # update: set flag, accumulate w/p, set suffix, finish or reject.
    actions = [
        "(and (= q 0) (or (= c 45) (= c 43) (= c 35) (= c 48)))",
        "(and (<= q 2) (<= 48 c 57) (or (= q 2) (> c 48)))",
        "(and (<= q 2) (= c 46))",
        "(and (or (= q 3) (= q 4)) (<= 48 c 57))",
        """(and (or (<= q 2) (= q 4))
            (ite fl (or (= c 101) (= c 69) (= c 103) (= c 71))
                 (or (= c 98) (= c 66) (= c 111) (= c 79) (= c 120) (= c 88))))""",
        "(and (= c (- 1)) (not (= q 3)) (< q 6))",
    ]
    reject = "(not (or " + " ".join(actions) + "))"
    count = "(+ " + " ".join(f"(ite {a} 1 0)" for a in actions + [reject]) + ")"
    z.group("integer/float specifier determinism and decimal accumulation",
            decl("q c n d") + decl("fl", "Bool") + """
            (assert (and (<= 0 q 6) (<= (- 1) c 255) (<= 0 d 9) (>= n 0)))""",
            [f"(= {count} 1)",
             f"(= (<= n (div (- {MAX} d) 10)) (<= (+ (* n 10) d) {MAX}))"],
            # Mutant permits zero as the initial width digit AND as a flag.
            [f"(and {actions[0]} (<= 48 c 57))"])
    z.group("sign/prefix/precision, alignment and zero padding", decl("w p f digits") +
            decl("neg prefix fl", "Bool") + """
        (assert (and (<= (- 1) w 100000) (<= (- 1) p (ite fl 350 100000))
                     (<= 1 digits (ite fl 1023 64)) (<= 0 f 4)))
        (define-fun extra () Int (+ (ite (or neg (= f 1)) 1 0)
                                      (ite (and (not fl) prefix (= f 2)) 2 0)))
        (define-fun zero () Bool (and (= f 3) (or fl (= p (- 1)))))
        (define-fun m () Int (ite zero (- w extra) (ite fl 0 p)))
        (define-fun zeros () Int (ite (> m digits) (- m digits) 0))
        (define-fun body () Int (+ extra digits zeros))
        (define-fun size () Int (ite (> w body) w body))
        (define-fun pos () Int (ite (= f 4) 0 (- size body)))""",
            ["""(and (<= 0 pos (+ pos extra zeros digits) size 100003)
                  (>= size w) (=> zero (= size body))
                  (=> (not fl) (>= (+ zeros digits) p))
                  (=> (not (= f 4)) (= (+ pos body) size)))"""],
            ["(and neg zero (> w (+ digits extra)) (> (+ extra digits (- w digits)) size))"])


def radix_checks(z):
    z.group("Int64.Min, signed magnitude inverse and alphabet",
            decl("x", "(_ BitVec 64)") + decl("d", "(_ BitVec 8)") + """
        (define-fun neg () Bool (bvslt x (_ bv0 64)))
        (define-fun mag () (_ BitVec 64) (ite neg (bvneg x) x))
        (define-fun byte () (_ BitVec 8) (ite (bvult d #x0a) (bvadd d #x30) (bvadd d #x57)))
        (define-fun low () (_ BitVec 8) (bvsub (bvor byte #x20) #x61))
        (define-fun decoded () (_ BitVec 8)
          (ite (bvule (bvsub byte #x30) #x09) (bvsub byte #x30)
            (ite (bvule low #x19) (bvadd low #x0a) #x64)))""",
            ["""(and (= (ite neg (bvneg mag) mag) x)
              (bvule mag (ite neg #x8000000000000000 #x7fffffffffffffff))
              (= (= mag #x8000000000000000) (= x #x8000000000000000))
              (=> neg (distinct mag (_ bv0 64))))""",
             "(=> (bvult d #x24) (= decoded d))"],
            ["(bvugt mag #x7fffffffffffffff)"])
    # Induct on v. Formatting v emits the canonical quotient followed by
    # its remainder, parsing that prefix returns q, and the guarded step
    # restores v. Conversely each accepted canonical last digit is unique.
    # Zero emits one '0'. Leading zeros, '+' and separators are aliases.
    claims = []
    for r in range(2, 37):
        claims.append(f"""(let ((q (div v {r})) (d (mod v {r})))
          (and (<= 0 d) (< d {r}) (= v (+ (* q {r}) d))
               (=> (> v 0) (< q v)) (=> (< v {r}) (= q 0))
               (<= q (div limit {r})) (>= (- limit (* q {r})) d)
               (=> (and (< k {r}) (= v (+ (* a {r}) k))) (and (= a q) (= k d)))
               (= (and (<= a (div limit {r})) (<= k (- limit (* a {r}))))
                  (<= (+ (* a {r}) k) limit))))""")
    z.group("radix 2..36 canonical bijection step and both parse overflow guards",
            decl("v limit a k") + f"""
            (assert (and (<= 0 v limit {MOD-1}) (>= a 0) (<= 0 k 35)))""",
            claims, [f"(and (= limit {MAX}) (= a (div limit 10)) (= k 8) (> (+ (* a 10) k) limit))"])
    z.group("power-of-two digit extraction", decl("v", "(_ BitVec 64)"),
            [f"""(and (= (bvlshr v (_ bv{s} 64)) (bvudiv v (_ bv{1<<s} 64)))
                  (= (bvand v (_ bv{(1<<s)-1} 64)) (bvurem v (_ bv{1<<s} 64))))"""
             for s in range(1, 6)])
    # clz64 is used only on nonzero inputs. With radix >= 3 the generic
    # quotient shrinks at least as fast as division by 3, leaving space
    # for a sign in the 44-byte array. The radix-2 path allocates exactly.
    z.group("radix digit count and backward store bounds",
            decl("bits v q") + f"""
        (assert (and (<= 1 bits 64) (<= 1 v {MOD-1}) (>= q 0) (<= (* 3 q) v)))""",
            [f"""(let ((n (div (+ bits {s-1}) {s})))
                   (and (<= 1 n 64) (< (* (- n 1) {s}) bits) (<= bits (* n {s}))))"""
             for s in range(1, 6)] +
            [f"(and (<= q (div v 3)) (= (div v {3**43}) 0))"],
            ["(and (= bits 64) (> (+ 1 bits) 64))"])


def growth_checks(z):
    # Model @OverflowWrapping in unbounded integers: each addition or
    # doubling of two nonnegative Int64s needs at most one subtraction.
    z.group("StringBuilder expand/appendGrowing, reserve, growLocal, toString",
            decl("cap end n") + f"""
        (assert (and (<= 0 end cap {MAX}) (> cap 0) (<= 0 n {MAX})))
        (define-fun wrap ((v Int)) Int (ite (> v {MAX}) (- v {MOD}) v))
        (define-fun need () Int (+ end n))
        (define-fun fits () Bool (>= (- cap end) n))
        (define-fun dbl () Int (wrap (* 2 cap)))
        (define-fun grow () Int (ite fits cap (ite (< dbl (wrap need)) (wrap need) dbl)))
        (define-fun half () Int (div cap 2))
        (define-fun inc () Int (+ cap half))
        (define-fun reserve () Int (ite fits cap (ite (< inc need) need inc)))
        (define-fun local () Int (ite fits cap (ite (< inc need) (+ need half) inc)))
        (define-fun throws () Bool (and (not fits) (or (> inc {MAX}) (> need {MAX}))))""",
            [f"(=> (<= need {MAX}) (and (<= cap grow {MAX}) (<= need grow) (>= (wrap need) end)))",
             f"(= (not throws) (and (<= cap reserve {MAX}) (<= need reserve)))",
             f"(=> (and (<= inc {MAX}) (<= (+ need half) {MAX})) (<= need local {MAX}))",
             "(=> (<= end 4294967295) (= (mod end 4294967296) end))"],
            ["(and (not fits) (< dbl need) (>= dbl 0))",
             f"(and (= cap {HI//2}) (= end cap) (= n cap) (= grow (- {HI})))",
             f"(and (= cap 32) (= end 1) (= n {MAX}) throws)"])


def math_checks(z):
    # Stein after the xor-swap: a>b>0. Equal and zero are terminal.
    # When a,b are odd the new pair is (a-t,t), t=(a-b)/2.
    # Removing a factor of 2 on just one side preserves common divisors
    # because the other side is odd. Certificates below work for arbitrary d.
    z.group("Stein gcd progress, no underflow, common factor restoration",
            decl("a b") + """
        (assert (> a b 0))
        (define-fun odd ((x Int)) Bool (= (mod x 2) 1))
        (define-fun t () Int (div (- a b) 2))
        (define-fun l () Int (ite (odd a) (ite (odd b) (- a t) a) (div a 2)))
        (define-fun r () Int (ite (odd a) (ite (odd b) t (div b 2))
                                  (ite (odd b) b (div b 2))))""",
            ["""(and (> l 0) (<= l a) (> r 0) (< (+ l r) (+ a b))
                     (=> (and (odd a) (not (odd b))) (and (= a l) (= b (* 2 r))))
                     (=> (and (not (odd a)) (odd b)) (and (= a (* 2 l)) (= b r)))
                     (=> (and (odd a) (odd b)) (and (= a (+ l r)) (= b (- l r))))
                     (=> (and (not (odd a)) (not (odd b))) (and (= a (* 2 l)) (= b (* 2 r)))))"""],
            ["(and (odd a) (odd b) (= (- a b) 2) (= (div (- a b) 4) 0))"])
    # A divisor d of an odd input must be odd. For d=2h+1,
    # 2t=d*k implies t=d*(t-h*k); the converse doubles the witness.
    # For two odd inputs, use 2t=a-b=d*(i-j), then a-t=d*(i-u).
    # The inverse is a=l+r, b=l-r. For even/even, scale both by 2.
    z.group("gcd divisibility certificates and lcm product identity",
            decl("h t k i j u g a b") + """
        (define-fun d () Int (+ (* 2 h) 1))""",
            ["""(= (- t (* d (- t (* h k)))) (* h (- (* d k) (* 2 t))))""",
             """(and (= (- (* d i) (* d j)) (* d (- i j)))
                     (= (- (* d i) (* d u)) (* d (- i u)))
                     (= (+ (* d i) (* d j)) (* d (+ i j)))
                     (= (* 2 (* d i)) (* d (* 2 i)))
                     (= (* 2 (* g i)) (* (* 2 g) i)))""",
             "(= (mod (* 2 h k) 2) 0)",
             # x=g*a, y=g*b; lcm=a*y=b*x.
             """(and (= (* g (* a (* g b))) (* (* g a) (* g b)))
                     (= (* a (* g b)) (* b (* g a))))"""])
    # In the Min branch the other negative operand is cast to unsigned
    # without abs. Its residue is 2*|Min|-|y|, preserving common divisors.
    z.group("signed gcd Min branch and representability",
            decl("x y d i j") + f"""
        (assert (and (<= 0 x {HI}) (<= 0 y {HI})))
        (define-fun reject () Bool
          (or (and (= x {HI}) (or (= y 0) (= y {HI}))) (and (= x 0) (= y {HI}))))""",
            [f"(= reject (and (or (> x 0) (> y 0)) (= (mod x {HI}) 0) (= (mod y {HI}) 0)))",
             """(and (= (- (* 2 d i) (* d j)) (* d (- (* 2 i) j)))
                     (= (- (* 2 d i) (* d (- (* 2 i) j))) (* d j)))"""],
            [f"(and (= x {HI}) (= y 2) (not reject))"])
    # q and rem are the Euclidean quotient/remainder of Max by |x/g|.
    z.group("signed and unsigned lcm division guard",
            decl("a b q rem") + """
        (assert (and (> a 0) (> b 0) (>= q 0) (<= 0 rem) (< rem a)))
        (define-fun limit () Int (+ (* a q) rem))""",
            ["(= (<= b q) (<= (* a b) limit))",
             "(=> (or (> a limit) (> b limit)) (> (* a b) limit))"],
            ["(and (= b q) (<= (* a b) limit))"])
    for e, m in ((5, 11), (8, 24), (11, 53)):
        fp = f"(_ FloatingPoint {e} {m})"
        z.group(f"IEEE Float{e+m} clamp including NaN, infinities and signed zero",
                decl("lo hi v", fp) + f"""
            (define-fun valid () Bool (and (fp.eq lo lo) (fp.eq hi hi) (not (fp.gt lo hi))))
            (define-fun clamp ((x {fp})) {fp}
                (ite (fp.lt x lo) lo (ite (fp.gt x hi) hi x)))
            (define-fun y () {fp} (clamp v))""",
                ["(= valid (fp.leq lo hi))",
                 """(=> valid (and (= (clamp y) y)
                      (ite (fp.isNaN v) (fp.isNaN y) (and (fp.leq lo y) (fp.leq y hi)))
                      (=> (and (fp.leq lo v) (fp.leq v hi)) (= y v))))"""],
                ["(and valid (fp.lt v lo) (not (fp.leq lo v)))"])
    z.group("pow Float64/Int64 exponent prefix and reciprocal branch",
            decl("e m p b r") + """
        (assert (and (> m 0) (>= p 1) (<= 0 b 1) (<= 0 r) (< r m)
                     (= e (+ (* p 2 m) (* b m) r))))""",
            ["""(and (= (div e m) (+ (* 2 p) b))
                 (= (- (div e m)) (- (* 2 (- p)) b))
                 (= (div e (* 2 m)) p))"""],
            ["(distinct (div e m) (* 2 p))"])


def bit_checks(z):
    for w in (8, 16, 32, 64):
        sort = f"(_ BitVec {w})"

        def bv(val):
            return f"(_ bv{val} {w})"

        def define(name, expr):
            return f"(define-fun {name} () {sort} {expr})\n"

        defs = decl("x y", sort) + decl("dist", "(_ BitVec 8)")
        defs += define("k", f"(bvand ((_ sign_extend {w-8}) dist) {bv(w-1)})")
        defs += f"""(define-fun rot ((v {sort}) (s {sort})) {sort}
                (ite (= s {bv(0)}) v (bvor (bvshl v s) (bvlshr v (bvsub {bv(w)} s)))))"""
        defs += define("low", "(bvand x (bvneg x))")
        defs += define("orig", f"(ite (and (bvslt x {bv(0)}) (distinct x {bv(1<<(w-1))}))"
                               f" (bvadd (bvneg x) {bv(1<<(w-1))}) x)")
        # Independently scan from both ends. Model uint8len via its
        # bit-length specification, checked against all table entries by BFS.
        def length(v, n):
            expr = bv(0)
            for i in range(n):
                expr = f"(ite (bvuge {v} {bv(1<<i)}) {bv(i+1)} {expr})"
            return expr

        def pop(indices):
            terms = [f"(ite (= ((_ extract {i} {i}) x) #b1) 1 0)" for i in indices]
            return "(+ " + " ".join(terms) + ")"

        defs += define("v0", "x") + define("offset0", bv(0)) + define("mask0", bv(1))
        j = 0
        for shift in (32, 16, 8, 4, 2, 1):
            if shift >= w:
                continue
            if shift == 4:
                defs += define("bits", f"(bvadd offset{j} {length('v'+str(j),8)})")
            defs += define(f"s{j}", f"(ite (bvuge v{j} {bv(1<<shift)}) {bv(shift)} {bv(0)})")
            defs += define(f"v{j+1}", f"(bvlshr v{j} s{j})")
            defs += define(f"mask{j+1}", f"(bvshl mask{j} s{j})")
            defs += define(f"offset{j+1}", f"(bvadd offset{j} s{j})")
            j += 1
        ctz = bv(w)
        for i in reversed(range(w)):
            ctz = f"(ite (= ((_ extract {i} {i}) x) #b1) {bv(i)} {ctz})"
        defs += define("tz", ctz)
        split = "(+ " + " ".join(pop(range(i, i+8)) for i in range(0, w, 8)) + ")"
        # A word and its complement contribute exactly one in each lane.
        # Prove this pointwise before summing to avoid exponential case splits.
        lanes = " ".join(
            f"(= (+ (ite (= ((_ extract {i} {i}) x) #b1) 1 0)"
            f" (ite (= ((_ extract {i} {i}) (bvnot x)) #b1) 1 0)) 1)"
            for i in range(w))
        z.group(f"{w}-bit countOnes, leadingZeros, trailingZeros, rotate, xor swap, pow mask",
                defs,
                [f"(= (bvsub {bv(w)} bits) (bvsub {bv(w)} {length('x',w)}))",
                 f"""(and (= low (bvshl {bv(1)} tz))
                       (= low (bvand orig (bvneg orig)))
                       (= (bvslt orig {bv(0)}) (bvslt x {bv(0)})))""",
                 f"""(=> (distinct x {bv(0)}) (and (= mask{j} (bvshl {bv(1)} (bvsub bits {bv(1)})))
                          (= v{j} {bv(1)})))""",
                 f"(= {pop(range(w))} {split})",
                 f"(and {lanes})",
                 f"(= (rot (rot x k) (bvand (bvneg k) {bv(w-1)})) x)",
                 """(let ((a (bvxor x y))) (let ((b (bvxor a y)))
                       (and (= b x) (= (bvxor a b) y))))"""],
                [f"(and (= k {bv(1)}) (distinct (rot x k) (bvshl x k)))"])


def main():
    z = Checks()
    format_checks(z)
    radix_checks(z)
    growth_checks(z)
    math_checks(z)
    bit_checks(z)
    print(f"[OK] Z3 timeout={TIMEOUT} ms, {z.proofs} proofs, {z.controls} witnesses")


if __name__ == "__main__":
    main()
