#!/usr/bin/env python3
"""Z3 proofs over arbitrary integers, with separate signed Int64 wrap checks.

Send SMT-LIB through libz3 so a system installation needs no Python bindings.
Each obligation first checks feasibility, then checks the negated conclusion.
"""

import ctypes as ct
from pathlib import Path

TIMEOUT = 15000


def library():
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            return ct.CDLL(name)
        except OSError:
            pass
    import z3

    return ct.CDLL(str(next((Path(z3.__file__).parent / "lib").glob("libz3.*"))))


def solve(script):
    z = library()
    ptr = ct.c_void_p
    z.Z3_mk_config.restype = ptr
    z.Z3_mk_context.argtypes = [ptr]
    z.Z3_mk_context.restype = ptr
    z.Z3_del_config.argtypes = [ptr]
    z.Z3_del_context.argtypes = [ptr]
    z.Z3_eval_smtlib2_string.argtypes = [ptr, ct.c_char_p]
    z.Z3_eval_smtlib2_string.restype = ct.c_char_p
    cfg = z.Z3_mk_config()
    ctx = z.Z3_mk_context(cfg)
    z.Z3_del_config(cfg)
    try:
        return z.Z3_eval_smtlib2_string(ctx, script.encode()).decode().split()
    finally:
        z.Z3_del_context(ctx)


def ints(names):
    return "".join(f"(declare-const {s} Int)\n" for s in names.split())


def prove(name, declarations, given, goal, mutant=False):
    script = f"""(set-option :timeout {TIMEOUT})
    {declarations}
    (assert (and {given}))
    (check-sat)
    (assert (not (and {goal})))
    (check-sat)"""
    result = solve(script)
    if result != ["sat", "sat" if mutant else "unsat"]:
        raise RuntimeError(f"{name} unexpected Z3 response {result}")
    print("[NEG] Z3 SAT" if mutant else "[PASS] Z3 UNSAT", name)


def deque_proofs():
    decl = (
        ints("c h t i j need")
        + """
    (declare-const data (Array Int Int))
    (define-fun size ((a Int) (b Int)) Int (ite (> a b) (+ (- c a) b) (- b a)))
    (define-fun inc ((k Int)) Int (ite (= k (- c 1)) 0 (+ k 1)))
    (define-fun dec ((k Int)) Int (ite (= k 0) (- c 1) (- k 1)))
    (define-fun pos ((k Int)) Int (ite (< (+ h k) c) (+ h k) (- (+ h k) c)))
    (define-fun n () Int (size h t))
    (define-fun growth () Int (+ c (div c 2)))
    (define-fun cap () Int (ite (< growth need) need growth))
    (define-fun span () Int (- c h))
    (define-fun src () Int (ite (< h t) (+ h i)
                            (ite (< i span) (+ h i) (- i span))))
    """
    )
    bounds = "(<= 2 c) (<= 0 h) (< h c) (<= 0 t) (< t c)"
    prove(
        "ring size, endpoints and wrap inverses",
        decl,
        bounds,
        """
        (<= 0 n) (< n c) (= (pos n) t) (= (= n 0) (= h t))
        (<= 0 (inc t)) (< (inc t) c) (<= 0 (dec h)) (< (dec h) c)
        (= (dec (inc t)) t) (= (inc (dec h)) h)
        (= (= (dec h) t) (= (+ n 1) c)) (= (= (inc t) h) (= (+ n 1) c))
        (=> (< (+ n 1) c) (and (= (size (dec h) t) (+ n 1))
                                (= (size h (inc t)) (+ n 1))))
        (=> (> n 0) (and (= (size (inc h) t) (- n 1))
                         (= (size h (dec t)) (- n 1)) (= (pos (- n 1)) (dec t))))""",
    )
    prove(
        "circular index is the modular remainder",
        decl,
        bounds + " (<= 0 i) (< i c)",
        "(<= 0 (pos i)) (< (pos i) c) (= (pos i) (mod (+ h i) c))",
    )
    prove(
        "injective circular positions",
        decl,
        bounds + " (<= 0 i) (< i j) (< j c)",
        "(distinct (pos i) (pos j))",
    )
    # Use a single subtraction for (h+i) mod c since h+i < 2c.
    for label, case, count in [
        ("contiguous", "(< h t)", "n"),
        ("wrapped", "(> h t)", "n"),
        ("transient full", "(= h t)", "c"),
    ]:
        given = f"{bounds} {case} (> need c) (<= 0 i) (< i {count})"
        prove(
            "resize " + label,
            decl,
            given,
            f"""
        (>= cap need) (< {count} cap) (< i cap) (<= 0 src) (< src c)
        (= src (pos i)) (= (select data src) (select data (pos i)))
        (=> (< h t) (< src t))
        (=> (and (>= h t) (>= i span)) (< src t))""",
        )
    prove(
        "missing second copy offset",
        decl,
        bounds + " (> h t) (<= span i) (< i n)",
        "(= (select data i) (select data (pos i)))",
        True,
    )


def maximum(a, b):
    return f"(ite (> {a} {b}) {a} {b})"


def close(a, b):
    return f"(<= (- 1) (- {a} {b}) 1)"


def bst_proofs():
    # A subtree is summarized by height and enclosing interval, including
    # an arbitrary interval for an empty leaf. Internal nodes are (L,key,R).
    def summary(t):
        if isinstance(t, str):
            return t + "h", t + "lo", t + "hi", "true", "true", f"(in{t} q)"
        l, k, r = t
        lh, low, a, lo, lb, lm = summary(l)
        rh, b, high, ro, rb, rm = summary(r)
        return (
            f"(+ 1 {maximum(lh, rh)})",
            low,
            high,
            f"(and {lo} {ro} (< {a} {k} {b}))",
            f"(and {lb} {rb} {close(lh, rh)})",
            f"(ite (< q {k}) {lm} (ite (> q {k}) {rm} true))",
        )

    for label, before, after, light, inner, outer in [
        ("right", (("a", "x", "b"), "y", "c"), ("a", "x", ("b", "y", "c")), "ch", "bh", "ah"),
        ("left", ("a", "x", ("b", "y", "c")), (("a", "x", "b"), "y", "c"), "ah", "bh", "ch"),
        (
            "left-right",
            (("a", "x", ("b", "y", "c")), "z", "d"),
            (("a", "x", "b"), "y", ("c", "z", "d")),
            "dh",
            None,
            "ah",
        ),
        (
            "right-left",
            ("a", "x", (("b", "y", "c"), "z", "d")),
            (("a", "x", "b"), "y", ("c", "z", "d")),
            "ah",
            None,
            "dh",
        ),
    ]:
        leaves = "abc" if inner else "abcd"
        decl = ints("x y z q")
        given = ""
        for s in leaves:
            decl += ints(f"{s}lo {s}hi {s}h") + f"(declare-fun in{s} (Int) Bool)\n"
            given += f" (>= {s}h 0) (<= {s}lo {s}hi) (=> (in{s} q) (<= {s}lo q {s}hi))"
        oldh, _, _, order, _, lookup = summary(before)
        newh, _, _, ordered, balanced, newlookup = summary(after)
        subtree = before[0] if light in ("ch", "dh") else before[2]
        sh, _, _, _, sb, _ = summary(subtree)
        ih = inner or f"(+ 1 {maximum('bh', 'ch')})"
        tilt = f"(<= {ih} {outer})" if inner else f"(> {ih} {outer})"
        prove(
            "abstract BST/AVL " + label,
            decl,
            f"{given} {order} {sb} (= {sh} (+ 2 {light})) {tilt}",
            f"{ordered} {balanced} (= {lookup} {newlookup}) (<= (- {oldh} 1) {newh} {oldh})",
        )


def btree_proofs():
    # B-tree rotation moves a whole edge child past the separator.
    # A,B,C are arbitrary ordered forests. x,y are the two explicit keys.
    decl = (
        ints("d donor small a x blo bhi y c ha hb hc q")
        + """
    ; 0,2,4 are edge subtrees A,B,C and 1,3 are hits on keys x,y.
    (define-fun route ((sep Int) (l Int) (hit Int) (r Int)) Int
        (ite (< q sep) l (ite (= q sep) hit r)))
    (define-fun beforeLeft () Int (route y (route x 0 1 2) 3 4))
    (define-fun afterLeft () Int (route x 0 1 (route y 2 3 4)))
    """
    )
    given = """(>= d 2) (<= d donor (- (* 2 d) 1)) (= small (- d 2))
               (< a x blo) (<= blo bhi) (< bhi y c) (>= ha 0) (= ha hb hc)"""
    for side in ("left", "right"):
        # Left borrow: [A x B] y [C] -> [A] x [B y C]. Right is inverse.
        left, sep, right = ("a", "x", "blo") if side == "left" else ("bhi", "y", "c")
        old = maximum(maximum("ha", "hb"), "hc")
        new = maximum("ha", maximum("hb", "hc"))
        if side == "right":
            old, new = new, old
        prove(
            "B-tree borrow " + side,
            decl,
            given,
            f"""
              (< {left} {sep} {right}) (= beforeLeft afterLeft)
              (<= (- d 1) (- donor 1) (- (* 2 d) 1))
              (<= (- d 1) (+ small 1) (- (* 2 d) 1))
              (= (+ donor small) (+ (- donor 1) (+ small 1)))
              (= (+ 2 {old}) (+ 2 {new})) (= ha hb) (= hb hc)""",
        )
    prove(
        "B-tree borrow loses middle child",
        decl,
        given,
        "(= beforeLeft (route x 0 1 (route y 4 3 4)))",
        True,
    )
    prove(
        "B-tree split and underflow merge bounds",
        decl,
        given,
        """
          (= (- (* 2 d) 1) (+ (- d 1) 1 (- d 1)))
          (<= (- d 1) (+ small 1 (- d 1)) (- (* 2 d) 1))""",
    )


def versions():
    decl = ints("lock v changes") + "(define-fun next () Int (+ v changes))"
    given = "(<= 0 lock v) (> changes 0) (<= next 9223372036854775807)"
    prove(
        "modCount strictly increases and invalidates snapshots before overflow",
        decl,
        given,
        "(> next v) (distinct lock next)",
    )
    prove("missed bump on structural change", decl, given, "(distinct lock v)", True)
    # ArrayDeque and ArrayStack use @OverflowWrapping. Beyond signed Max,
    # inequality survives until a complete cycle, signed monotonicity does not.
    bv = """(declare-const v (_ BitVec 64)) (declare-const k (_ BitVec 64))
            (define-fun next () (_ BitVec 64) (bvadd v k))"""
    prove(
        "wrapping counter detects every nonzero modular delta",
        bv,
        "(distinct k (_ bv0 64))",
        "(distinct next v)",
    )
    prove(
        "unconditional signed monotonicity across wrap", bv, "(= k (_ bv1 64))", "(bvsgt next v)", True
    )


if __name__ == "__main__":
    deque_proofs()
    bst_proofs()
    btree_proofs()
    versions()
