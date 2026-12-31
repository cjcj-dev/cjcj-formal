#!/usr/bin/env python3
"""Pure SMT-LIB obligations. Each proof requires SAT premises and UNSAT negation.

Calendar days are zero based from Monday 0001-01-01. ISO week and weekday
are one based. Duration uses unbounded integer intermediates so every Int64
range check can be compared with the exact result before narrowing.
"""
import ctypes
import shutil
import subprocess

TIMEOUT = 15000  # milliseconds per check-sat


def solve(script):
    if shutil.which("z3"):
        return subprocess.run(["z3", "-in", "-smt2"], input=script, text=True,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ImportError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)

    # The system may provide only the Z3 C API.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Z3 required (z3, z3-solver or libz3)")
    ptr, string = ctypes.c_void_p, ctypes.c_char_p
    for fn, args, result in (
        (lib.Z3_mk_config, [], ptr), (lib.Z3_del_config, [ptr], None),
        (lib.Z3_mk_context, [ptr], ptr), (lib.Z3_del_context, [ptr], None),
        (lib.Z3_eval_smtlib2_string, [ptr, string], string),
    ):
        fn.argtypes, fn.restype = args, result
    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


COMMON = """
(define-fun lo () Int (- 9223372036854775808))
(define-fun hi () Int 9223372036854775807)
(define-fun fits ((v Int)) Bool (<= lo v hi))
; Cangjie integer division truncates toward zero. d is positive.
(define-fun quot ((x Int) (d Int)) Int
  (ite (< x 0) (- (div (- x) d)) (div x d)))
"""


def check(label, variables, premises, conclusion, definitions="", *, negative=False):
    decls = "".join(f"(declare-const {v} Int)\n" for v in variables.split())
    script = f"""(set-option :timeout {TIMEOUT})
{COMMON}{decls}{definitions}
(assert {premises})
(check-sat)
(assert (not {conclusion}))
(check-sat)
"""
    expected = ["sat", "sat" if negative else "unsat"]
    result = solve(script).split()
    if result != expected:
        raise AssertionError(f"{label} expected {expected}, got {result}\n{script}")
    print(f"[{'NEG' if negative else 'SMT'}] {label} ({result[-1]})")


GREGORIAN = """
(define-fun leap ((y Int)) Bool
  (and (= (mod y 4) 0) (or (distinct (mod y 100) 0) (= (mod y 400) 0))))
(define-fun span ((y Int)) Int (ite (leap y) 366 365))
; daysAD1ToYear takes a positive year. 'before' extends the floor
; formula to all signed years for the independent specification.
(define-fun before ((y Int)) Int
  (let ((n (- y 1))) (+ (* 365 n) (div n 4) (- (div n 100)) (div n 400))))
(define-fun jan ((y Int)) Int
  (ite (= y 0) (- 366)
    (ite (> y 0) (before y) (- (+ (before (- 1 y)) 366)))))
"""


def calendar():
    check("daysSinceAD1 including year zero", "y", "true",
          "(= (jan y) (before y))", GREGORIAN)
    check("Gregorian leap rule and 400-year recurrence", "y", "true",
          """(and (= (- (before (+ y 1)) (before y)) (span y))
                  (= (- (before (+ y 400)) (before y)) 146097)
                  (= (leap y) (leap (+ y 400))))""", GREGORIAN)
    # toYearAndSecond rebases negative dates by exactly 2,500,000 cycles.
    # Prove the inverse within one arbitrary cycle, including both clamps.
    check("toYearAndSecond cycle decomposition", "d", "(<= 0 d 146096)",
          """(and (<= 1 y 400) (<= 0 day) (< day (span y))
                  (= d (+ (before y) day)))""", GREGORIAN + """
(define-fun clamp ((q Int)) Int (- q (div q 4)))
(define-fun c () Int (clamp (div d 36524)))
(define-fun r () Int (- d (* 36524 c)))
(define-fun b () Int (div r 1461))
(define-fun a () Int (clamp (div (mod r 1461) 365)))
(define-fun y () Int (+ 1 (* 100 c) (* 4 b) a))
(define-fun day () Int (- (mod r 1461) (* 365 a)))
""")
    check("addMonths signed quotient and month correction", "y m n",
          "(and (<= (- 999999999) y 999999999) (<= 1 m 12) (fits n) (fits (+ m n)))",
          """(and (fits year) (<= 1 month 12)
                  (= (+ (* 12 year) month) (+ (* 12 y) m n)))""", """
(define-fun q () Int (quot (+ m n) 12))
(define-fun r () Int (- (+ m n) (* 12 q)))
(define-fun year () Int (+ y q (ite (< r 1) (- 1) 0)))
(define-fun month () Int (ite (< r 1) (+ 12 r) r))
""")
    check("century rule mutation", "y", "(<= 1600 y 2100)",
          "(= (leap y) (= (mod y 4) 0))", GREGORIAN, negative=True)


# j is January 1. The two proofs quantify over MORE than Gregorian years:
# arbitrary absolute starts, and arbitrary adjacent lengths of 365 or 366.
# The independent inverse anchors week one to the Monday containing Jan 4.
ISO = """
(define-fun monday ((jan1 Int)) Int (- (+ jan1 3) (mod (+ jan1 3) 7)))
(define-fun weeks ((jan1 Int) (n Int)) Int
  (div (- (monday (+ jan1 n)) (monday jan1)) 7))
(define-fun decode ((jan1 Int) (w Int) (wd Int)) Int
  (+ (monday jan1) (* 7 (- w 1)) (- wd 1)))
; getDayOfWeek: Sunday is zero, negative remainders corrected into [0,6].
(define-fun dow ((x Int)) Int (mod (+ x 1) 7))
(define-fun weekday ((x Int)) Int (ite (= (dow x) 0) 7 (dow x)))
; isoWeek calls adjustYearAndSecond with -df days. Time of day cancels.
(define-fun shift ((x Int)) Int (ite (= (dow x) 0) (- 3) (- 4 (dow x))))
(define-fun change ((t Int) (n Int)) Int (ite (< t 0) (- 1) (ite (>= t n) 1 0)))
(define-fun adjusted ((t Int) (prev Int) (n Int)) Int
  (ite (< t 0) (+ t prev) (ite (>= t n) (- t n) t)))
(define-fun week ((t Int)) Int (+ 1 (div t 7)))
"""
NEIGHBORS = "(and (<= 365 prev 366) (<= 365 n 366) (<= 365 following 366))"


def iso():
    check("isoWeek seconds reduce to whole days", "t prev n tod",
          """(and (<= (- 3) t 368) (<= 365 prev 366) (<= 365 n 366)
                  (<= 0 tod 86399))""",
          """(and (= (change seconds current) (change t n))
                  (= converted (+ (* 86400 (adjusted t prev n)) tod))
                  (<= 0 converted 4294967295)
                  (= (+ 1 (div converted 604800)) (week (adjusted t prev n))))""", ISO + """
(define-fun seconds () Int (+ (* 86400 t) tod))
(define-fun current () Int (* 86400 n))
(define-fun converted () Int (adjusted seconds (* 86400 prev) current))
""")
    check("ISO weeks per year and week 53 criterion", "j n", "(<= 365 n 366)",
          """(and (<= 52 (weeks j n) 53)
                  (= (= (weeks j n) 53)
                     (or (= (dow j) 4) (and (= n 366) (= (dow j) 3)))))""", ISO)
    check("Gregorian day -> ISO year/week/weekday -> day", "j prev n following d",
          f"(and {NEIGHBORS} (<= 0 d) (< d n))",
          """(and (= dy (ite (< x (monday j)) (- 1) (ite (>= x (monday (+ j n))) 1 0)))
                  (<= 0 a) (< a size) (<= 1 (week a) (weeks base size))
                  (<= 1 (weekday x) 7)
                  (= (decode base (week a) (weekday x)) x))""", ISO + """
(define-fun x () Int (+ j d))
(define-fun t () Int (+ d (shift x)))
(define-fun dy () Int (change t n))
(define-fun base () Int (ite (< dy 0) (- j prev) (ite (> dy 0) (+ j n) j)))
(define-fun size () Int (ite (< dy 0) prev (ite (> dy 0) following n)))
(define-fun a () Int (adjusted t prev n))
""")
    # Start from an arbitrary *valid* ISO triple. Select the civil year
    # of its decoded day and run the source forward again from that year.
    check("ISO year/week/weekday -> Gregorian day -> ISO triple", "j prev n following w wd",
          f"(and {NEIGHBORS} (<= 1 w (weeks j n)) (<= 1 wd 7))",
          """(and (<= 0 d) (< d size)
                  (= (+ civil (change t size)) 0)
                  (= (week (adjusted t prior size)) w) (= (weekday x) wd))""", ISO + """
(define-fun x () Int (decode j w wd))
(define-fun civil () Int (ite (< x j) (- 1) (ite (>= x (+ j n)) 1 0)))
(define-fun start () Int (ite (< civil 0) (- j prev) (ite (> civil 0) (+ j n) j)))
(define-fun size () Int (ite (< civil 0) prev (ite (> civil 0) following n)))
; In the previous civil year the Thursday lies in j's year, so prior is unused.
(define-fun prior () Int (ite (> civil 0) n prev))
(define-fun d () Int (- x start))
(define-fun t () Int (+ d (shift x)))
""")
    check("Sunday correction mutation", "x", "true",
          "(= (shift x) (- 4 (dow x)))", ISO, negative=True)


DURATION = """
(define-fun B () Int 1000000000)
(define-fun total ((s Int) (n Int)) Int (+ (* s B) n))
(define-fun canonical ((s Int) (n Int)) Bool (and (fits s) (<= 0 n) (< n B)))
(define-fun minD () Int (total lo 0))
(define-fun maxD () Int (total hi (- B 1)))
(define-fun representable ((x Int)) Bool (<= minD x maxD))
(define-fun addOverflow ((a Int) (b Int) (c Int)) Bool
  (ite (> b 0) (> a (- hi b c))
    (ite (< b 0) (< a (- lo (+ b c))) (and (distinct c 0) (= a hi)))))
(define-fun checkSub ((a Int) (b Int) (c Int)) Bool
  (ite (> b 0) (< a (+ lo b c))
    (ite (< b 0) (> a (+ hi (+ b c))) (and (distinct c 0) (= a lo)))))
"""
PAIR = "(and (canonical a u) (canonical b v))"


def duration():
    # Duration.of is an internal one-step carry/borrow helper. Do not
    # silently extend it to a divmod on arbitrary Int64 nanoseconds.
    check("Duration.of single-step normalization and bounds", "s n",
          "(and (fits s) (<= (- B) n) (< n (* 2 B)))",
          """(and (= reject (not (representable (total s n))))
                  (=> (not reject)
                      (and (canonical sec ns) (= (total sec ns) (total s n)))))""",
          DURATION + """
(define-fun reject () Bool (or (and (< n 0) (= s lo)) (and (>= n B) (= s hi))))
(define-fun carry () Int (ite (< n 0) (- 1) (ite (>= n B) 1 0)))
(define-fun sec () Int (+ s carry))
(define-fun ns () Int (- n (* B carry)))
""")
    check("Duration canonical uniqueness and lexicographic order", "a u b v", PAIR,
          """(and (= (= (total a u) (total b v)) (and (= a b) (= u v)))
                  (= (> (total a u) (total b v)) (or (> a b) (and (= a b) (> u v)))))""",
          DURATION)
    for op, guard, carry in (("+", "addOverflow", "(>= raw B)"),
                             ("-", "checkSub", "(< raw 0)")):
        # Check the actual parenthesization too. Evaluating a+b before
        # adding the carry could overflow even for a representable sum.
        defs = DURATION + f"""
(define-fun raw () Int ({op} u v))
(define-fun c () Int (ite {carry} 1 0))
(define-fun ns () Int ({'-' if op == '+' else '+'} raw (* B c)))
(define-fun inner () Int (ite (< b 0) (+ b c) ({op} a b)))
(define-fun sec () Int (ite (< b 0) ({op} a inner) ({op} inner c)))
(define-fun exact () Int ({op} (total a u) (total b v)))
"""
        check(f"Duration {op} {guard} including intermediate bounds", "a u b v", PAIR,
              f"""(and (= ({guard} a b c) (not (representable exact)))
                       (=> (not ({guard} a b c))
                           (and (fits inner) (canonical sec ns) (= (total sec ns) exact))))""",
              defs)
        check(f"omit {op} carry/borrow in guard", "a u b v", PAIR,
              f"(= ({guard} a b 0) (not (representable exact)))", defs, negative=True)
    # hiPart and lowPart split the unsigned multiplier at base 10^9.
    # With no whole seconds, the carry alone cannot reach SECS_MAX.
    check("u32MulU64 exact fractional product and carry", "n hiPart lowPart",
          """(and (<= 0 n) (< n B) (>= hiPart 0) (<= 0 lowPart) (< lowPart B)
                  (<= (total hiPart lowPart) (- lo)))""",
          """(and (<= 0 res hi) (<= 0 count) (< count (- lo))
                  (= (total count (mod res B)) (* n (total hiPart lowPart))))""",
          DURATION + """
(define-fun res () Int (* n lowPart))
(define-fun count () Int (+ (* n hiPart) (div res B)))
""")
    check("tryU64Mul magnitude cutoff", "s m",
          "(and (< 0 s) (<= s (- lo)) (<= 0 m (- lo)))",
          "(= (> m (div (- lo) s)) (> (* s m) (- lo)))", DURATION)
    check("durMul carry and asymmetric Min endpoint", "p c ns sign",
          "(and (<= 0 p (- lo)) (<= 0 c (- lo)) (<= 0 ns) (< ns B) (<= 0 sign 1))",
          """(= (and (<= c (- (- lo) p))
                     (or (distinct (+ p c) (- lo)) (and (= sign 0) (= ns 0))))
                (representable (ite (= sign 1) (total (+ p c) ns) (- (total (+ p c) ns)))))""",
          DURATION)
    same_sign = DURATION + """
(define-fun adjust () Bool (and (< s 0) (> n 0)))
(define-fun sec () Int (ite adjust (+ s 1) s))
(define-fun ns () Int (ite adjust (- n B) n))
(define-fun reject ((d Int)) Bool
  (or (and (> sec 0) (> sec (quot (- hi ns) d)))
      (and (< sec 0) (< sec (quot (- lo ns) d)))))
(define-fun units ((d Int)) Int (+ (* sec d) (quot (* ns d) B)))
"""
    check("toSameSign, abs and toNanoseconds guards", "s n", "(canonical s n)",
          """(and (= sec (quot (total s n) B)) (= (total sec ns) (total s n))
                  (= (= sec lo) (not (representable (- (total s n)))))
                  (= (reject B) (not (fits (total s n))))
                  (= (units B) (total s n)))""", same_sign)
    for scale, unit in ((1000000, "microseconds"), (1000, "milliseconds")):
        check(f"getResult accepted {unit} fit and truncate toward zero", "s n",
              f"(and (canonical s n) (not (reject {scale})))",
              f"""(and (fits (units {scale}))
                       (= (units {scale}) (quot (total s n) {10**9 // scale})))""", same_sign)
        for polarity in (1, -1):
            conversion_witness(scale, unit, polarity, same_sign)


def conversion_witness(scale, unit, polarity, definitions):
    # Last full signed second plus one millisecond of the same sign.
    # divmod produces the canonical pair even for a negative duration.
    whole = polarity * ((2**63 - 1) // scale)
    s, ns = divmod(whole * 10**9 + polarity * 10**6, 10**9)
    value = whole * scale + polarity * (scale // 1000)
    witness = solve(f"""(set-option :timeout {TIMEOUT})
(declare-const s Int) (declare-const n Int)
{COMMON}{definitions}
(assert (and (= s {s}) (= n {ns}) (canonical s n)
             (reject {scale}) (= (units {scale}) {value}) (fits (units {scale}))))
(check-sat)
""").strip()
    if witness == "sat":
        line = 589 if polarity > 0 else 591
        print(f"[FIND] stdlib/libs/std/core/duration.cj:{line} getResult rejects "
              f"({s}s, {ns}ns) although {value} {unit} fit Int64. "
              "It subtracts raw nanoseconds from the target-unit bound.")
    elif witness != "unsat":
        raise AssertionError(f"unexpected conversion result {witness}")


def monotime():
    # No assumption about the OS clock implementation. A timestamp is a
    # nonnegative canonical Duration. Compare two samples or translate both.
    check("MonoTime signed offset guards and nonnegative advancement", "d r",
          "(and (<= 0 d maxD) (representable r))",
          """(and (= (or (> r (- maxD d)) (< r (- d))) (not (<= 0 (+ d r) maxD)))
                  (= (or (> (- d maxD) r) (< d r)) (not (<= 0 (- d r) maxD)))
                  (=> (and (>= r 0) (<= r (- maxD d))) (<= d (+ d r))))""", DURATION)
    check("MonoTime ordered samples, difference and translation", "d e r",
          """(and (<= 0 d e maxD) (representable r)
                  (<= 0 (+ d r) maxD) (<= 0 (+ e r) maxD))""",
          """(and (representable (- e d)) (>= (- e d) 0)
                  (<= (+ d r) (+ e r)) (= (- (+ e r) (+ d r)) (- e d)))""", DURATION)


# normalizePart/processDotDot. A stable root ending in a separator clamps
# "..". Tokens -2, -1, 0 represent empty, ".", "..". Positive integers
# are arbitrary distinct names. Only array cells [0,depth) are live.
# A canonical list has no skips, no rooted "..", no name followed by "..".
# This is local: check one arbitrary cell with its predecessor.
STACK = """
(declare-const rooted Bool)
(declare-const st (Array Int Int))
(define-fun valid ((a (Array Int Int)) (i Int)) Bool
  (or (> (select a i) 0)
      (and (= (select a i) 0) (not rooted)
           (or (= i 0) (= (select a (- i 1)) 0)))))
(define-fun topName () Bool (and (> depth 0) (> (select st (- depth 1)) 0)))
(define-fun pop () Bool (and (= token 0) topName))
(define-fun push () Bool
  (or (> token 0) (and (= token 0) (not topName) (or (> depth 0) (not rooted)))))
(define-fun size () Int (+ depth (ite pop (- 1) (ite push 1 0))))
(define-fun out () (Array Int Int) (ite push (store st depth token) st))
"""


def path():
    # First pass induction starts with the empty stack (no live cell).
    # For the step only the old top and the cell being checked are needed.
    check("Path.normalize canonical stack preserved at any depth", "depth token i",
          """(and (>= depth 0) (>= token (- 2)) (>= i 0)
                  (=> (> depth 0) (valid st (- depth 1)))
                  (=> (< i depth) (valid st i)))""",
          """(and (>= size 0) (=> (< i size) (valid out i))
                  (=> (and (< i depth) (< i size)) (= (select out i) (select st i))))""",
          STACK)
    # Second pass induction: st agrees with the first result a through
    # depth-1. Its next canonical token must extend the prefix by one,
    # preserving every earlier cell. At depth=len(a), all cells agree.
    replay = """(and (<= 0 depth) (< depth n) (<= 0 i depth)
                     (valid a depth) (= token (select a depth))
                     (=> (> depth 0) (= (select st (- depth 1)) (select a (- depth 1))))
                     (=> (< i depth) (= (select st i) (select a i))))"""
    defs = STACK + "(declare-const a (Array Int Int))"
    goal = "(and (= size (+ depth 1)) (= (select out i) (select a i)))"
    check("Path.normalize idempotence by canonical prefix replay",
          "depth token i n", replay, goal, defs)
    check("Path.normalize empty result replays as root or dot", "depth token",
          "(and (= depth 0) (= token (ite rooted (- 2) (- 1))))", "(= size 0)", STACK)
    check("mutation cancelling consecutive relative parents", "depth token i n", replay, goal,
          defs.replace("(> (select st (- depth 1)) 0)", "(>= (select st (- depth 1)) 0)"),
          negative=True)


def main():
    calendar()
    iso()
    duration()
    monotime()
    path()


if __name__ == "__main__":
    main()
