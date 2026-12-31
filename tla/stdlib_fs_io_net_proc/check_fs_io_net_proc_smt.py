#!/usr/bin/env python3
"""Proof obligations for source-level abstractions. Run directly or via the suite.

Use the Z3 SMT-LIB API so a system libz3 suffices without pip or a CLI.
Every theorem checks satisfiable premises, then UNSAT of its negation.
"""
import ctypes as C
import sys
from pathlib import Path

TIMEOUT = 15000
MAX = (1 << 63) - 1


def load_z3():
    candidates = ["libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"]
    for directory in sys.path:
        candidates.extend(map(str, (Path(directory) / "z3/lib").glob("libz3.*")))
    for name in candidates:
        try:
            lib = C.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Install libz3 or z3-solver")
    ptr, string = C.c_void_p, C.c_char_p
    for name, ret, args in [
        ("Z3_mk_config", ptr, []), ("Z3_del_config", None, [ptr]),
        ("Z3_mk_context", ptr, [ptr]), ("Z3_del_context", None, [ptr]),
        ("Z3_eval_smtlib2_string", string, [ptr, string]),
    ]:
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = ret, args
    return lib


Z3 = load_z3()


def check(label, variables, premise, property_, definitions="", *, mutant=False):
    decls = "".join(f"(declare-const {v} Int)\n" for v in variables.split())
    query = f"""
(set-option :timeout {TIMEOUT})
(define-fun M () Int {MAX})
(define-fun nat ((x Int)) Bool (<= 0 x M))
(define-fun signed ((x Int)) Bool (<= (- (- M) 1) x M))
(define-fun low ((x Int) (y Int)) Int (ite (< x y) x y))
(define-fun high ((x Int) (y Int)) Int (ite (> x y) x y))
{decls}
{definitions}
(assert {premise})
(check-sat)
(assert (not {property_}))
(check-sat)
"""
    cfg = Z3.Z3_mk_config()
    ctx = Z3.Z3_mk_context(cfg)
    Z3.Z3_del_config(cfg)
    try:
        answer = Z3.Z3_eval_smtlib2_string(ctx, query.encode()).decode().split()
        if answer != ["sat", "sat" if mutant else "unsat"]:
            detail = ""
            if answer == ["sat", "sat"]:
                detail = Z3.Z3_eval_smtlib2_string(ctx, b"(get-model)").decode()
            raise RuntimeError(f"{label}: unexpected {answer} {detail}")
        print(f"[{'NEG' if mutant else 'SMT'}] {answer[-1].upper()} {label}")
    finally:
        Z3.Z3_del_context(ctx)


def paths():
    # After successful root lexing, root bytes are protected. Tokens 0,1,>=2
    # denote empty/dot, dot-dot, and distinct ordinary names. A normal prefix
    # consists of u unmatched parents followed by n-u ordinary names.
    defs = """
(declare-const a (Array Int Int))
(define-fun rooted () Bool (>= r 2))
(define-fun shape ((depth Int) (ups Int) (j Int) (v Int)) Bool
  (and (<= 0 ups depth) (=> rooted (= ups 0))
       (=> (and (<= 0 j) (< j depth)) (ite (< j ups) (= v 1) (>= v 2)))))
(define-fun pop () Bool (and (= x 1) (> n 0) (> (select a (- n 1)) 1)))
(define-fun push () Bool (or (>= x 2) (and (= x 1) (not pop) (not rooted))))
(define-fun nn () Int (ite push (+ n 1) (ite pop (- n 1) n)))
(define-fun uu () Int (ite (and push (= x 1)) (+ u 1) u))
(define-fun b () (Array Int Int) (ite push (store a n x) a))
"""
    pre = """(and (<= 0 r 5) (>= x 0)
              (shape n u i (select a i)) (shape n u (- n 1) (select a (- n 1))))"""
    vs = "r n u i x"
    check("Path empty stack base", vs, "(<= 0 r 5)",
          "(shape 0 0 i (select a i))", defs)
    check("Path normalizePart induction / protected root", vs, pre,
          """(and (shape nn uu i (select b i))
              (=> (and (<= 0 i) (< i (low n nn))) (= (select b i) (select a i)))
              (=> (and rooted (= n 0) (= x 1)) (= nn 0)))""", defs)
    # Induction on a replayed normal prefix: the next token can only
    # extend that prefix, preserving every name, including repeated names.
    check("Path normalization idempotence / normal prefix replay", vs,
          f"(and {pre} (or (>= x 2) (and (= x 1) (not rooted) (= n u))))",
          """(and (= nn (+ n 1)) (= (select b n) x)
              (=> (and (<= 0 i) (< i n)) (= (select b i) (select a i))))""", defs)
    check("Path drop dot including empty rendering and drive guard", vs,
          f"(and {pre} (= x 0))", "(and (= nn n) (= uu u) (= a b))", defs)
    check("Path slash canonicalization and root byte preservation", "w c i rootLen dst",
          "(and (<= 0 w 1) (<= 0 c 255) (<= 0 i) (< i rootLen) (>= dst rootLen))",
          """(and (= (canon (canon c)) (canon c)) (< i dst)
               (= (slash c) (slash (canon c))) (=> (not (slash c)) (= c (canon c))))""",
          """(define-fun slash ((v Int)) Bool (or (= v 47) (and (= w 1) (= v 92))))
             (define-fun canon ((v Int)) Int (ite (slash v) (ite (= w 1) 92 47) v))""")
    check("mutant permits parent above root", vs,
          f"(and {pre} rooted (= n 0) (= x 1))", "(shape 1 1 0 x)", defs, mutant=True)


def buffers():
    vs = "p a c n"
    pre = "(and (nat p) (signed a) (nat c) (<= 0 (+ p a) c) (nat n))"
    defs = """
(define-fun eof () Int (+ p a))
(define-fun take () Int (low (high a 0) n))
(define-fun pos () Int (+ p (high a 0)))
(define-fun need () Bool (> n (- c pos)))
(define-fun base () Int (ite (< a 0) p c))
(define-fun half () Int (div c 2))
(define-fun cap () Int (ite need (high (+ base n) (+ c half)) c))
"""
    check("ByteBuffer read and readByte", vs, pre,
          """(and (nat (+ p take)) (signed (- a take)) (<= 0 take n)
          (= (+ (+ p take) (- a take)) eof)
          (=> (> take 0) (<= (+ p take) c)))""", defs)
    check("ByteBuffer sparse append / reserve / checked growth", vs,
          f"(and {pre} (=> need (and (<= base (- M n)) (<= c (- M half)))))",
          """(and (nat pos) (signed (- c pos)) (nat cap) (>= cap c)
             (nat (+ (high a 0) n)) (<= (+ pos n) cap)
             (= (+ p (+ (high a 0) n)) (+ (high p eof) n))
             (=> (not need) (<= (+ pos n) c)))""", defs)
    check("ByteBuffer checkGrowSize rejects overflowing sum", "c n",
          "(and (nat c) (nat n))", "(= (> c (- M n)) (> (+ c n) M))")
    check("ByteBuffer setLength", vs, f"(and {pre} (=> (> n c) (<= c (- M half))))",
          """(and (nat (low p n)) (nat (- n (low p n)))
              (= (+ (low p n) (- n (low p n))) n)
              (<= n (ite (> n c) (high n (+ c half)) c) M))""", defs)
    seek = defs + """
(define-fun target () Int (+ (ite (= mode 0) 0 (ite (= mode 1) p eof)) d))
(define-fun rem2 () Int (+ a (- p target)))
"""
    check("ByteBuffer Begin/Current/End successful seek incl. beyond EOF", vs+" mode d",
          f"(and {pre} (<= 0 mode 2) (signed d) (nat target))",
          """(and (signed (- p target)) (signed rem2) (= (+ target rem2) eof)
             (= (< rem2 0) (> target eof)))""", seek)
    check("mutant read advances without consuming", vs, f"(and {pre} (> take 0))",
          "(= (+ p take a) eof)", defs, mutant=True)

    # f = underlying physical cursor, z = bytes delivered in this call.
    inp = """(and (nat c) (> c 0) (<= 0 p c) (<= -1 a (- c p))
                  (nat f) (<= (high a 0) f) (nat n) (nat z) (nat (+ z n)))"""
    iv = "p a c f n z"
    idef = """(define-fun unread () Int (high a 0))
              (define-fun k () Int (low unread n))"""
    check("BufferedInputStream copy / StringReader consume", iv, inp,
          """(and (<= 0 (+ p k) c) (<= -1 (- a k) (- c (+ p k)))
             (= (- f (high (- a k) 0)) (+ (- f unread) k))
             (nat (+ z k)) (= (+ (+ z k) (- n k)) (+ z n)))""", idef)
    check("BufferedInputStream direct read, aligned slice and short read", iv+" got",
          f"(and {inp} (= a 0) (>= n c) (<= 0 got (- n (mod n c))) (nat (+ f got)))",
          """(and (<= 1 (- n (mod n c)) n) (nat (+ z (- n (mod n c))))
             (nat (+ z got)) (nat (- n got)) (= (+ z got (- n got)) (+ z n)))""")
    check("StringReader compact / buffered refill", iv+" got",
          f"(and {inp} (>= a 0) (<= 1 got (- c a)) (nat (+ f got)))",
          "(and (<= 0 (+ a got) c) (= (- (+ f got) (+ a got)) (- f a)))")
    check("BufferedInputStream Current compensation / EOF", iv+" d",
          f"(and {inp} (signed d) (nat (+ (- f unread) d)))",
          "(and (signed (- d unread)) (= (+ f (- d unread)) (+ (- f unread) d)))", idef)
    out = "(and (nat c) (> c 0) (<= 0 p c) (nat n) (nat f))"
    odef = """
(define-fun fit () Bool (and (< n c) (<= n (- c p))))
(define-fun sent () Int (ite fit 0 (+ p (ite (>= n c) n 0))))
(define-fun pending () Int (ite fit (+ p n) (ite (>= n c) 0 n)))
"""
    check("BufferedOutputStream fit, flush and bypass", "p c n f", out,
          """(and (<= 0 pending c) (= (+ sent pending) (+ p n))
             (=> (nat (+ f p n)) (nat (+ f sent))))""", odef)
    check("BufferedOutputStream flush before Current seek", "p c n f d",
          f"(and {out} (signed d) (nat (+ f p)) (nat (+ f p d)))",
          "(and (nat (+ (+ f p) d)) (= (+ (+ f p) d) (+ f (+ p d))))")
    check("StringWriter writeln fast path", "p c n f", f"(and {out} (< n (- c p)))",
          "(and (< (+ p n) c) (<= 1 (+ p n 1) c))")
    check("mutant drops pending bytes on bypass", "p c n f",
          f"(and {out} (> p 0) (>= n c))", "(= (+ n pending) (+ p n))", odef, mutant=True)


def field_codec(label, radix, limit, width):
    # Minimal-width ASCII encoder, followed by the parser's digit fold.
    defs = """
(define-fun encode ((d Int)) Int (ite (< d 10) (+ 48 d) (+ 87 d)))
(define-fun decode ((c Int)) Int
    (ite (<= 48 c 57) (- c 48) (ite (<= 97 c 102) (- c 87) 255)))
"""
    goals = []
    for length in range(1, width+1):
        lo = radix**(length-1) if length > 1 else 0
        hi = radix**length
        value = "0"
        valid = []
        for k in reversed(range(length)):
            char = f"(encode (mod (div x {radix**k}) {radix}))"
            d = f"(decode {char})"
            valid.append(f"(<= 0 {d} {radix-1})")
            if k == length-1 and length > 1:
                valid.append(f"(distinct {char} 48)")
            value = f"(+ (* {value} {radix}) {d})"
        goals.append(f"(and (<= {lo} x) (< x {hi}) {' '.join(valid)} (= {value} x))")
    check(label+" canonical ASCII round-trip", "x", f"(<= 0 x {limit})",
          "(or "+" ".join(goals)+")", defs)


def addresses():
    field_codec("IPv4 octet", 10, 255, 3)
    field_codec("IPv6 hextet", 16, 65535, 4)
    # Decode one more decimal digit after recursively formatting the quotient.
    # A one-digit base case follows from the octet lemma.
    check("IPv6 scope decimal round-trip induction", "x", "(<= 10 x 4294967295)",
          """(and (< 0 (div x 10) x) (<= 48 digit 57)
              (= x (+ (* 10 (div x 10)) (- digit 48))) (< x 10000000000))""",
          "(define-fun digit () Int (+ 48 (mod x 10)))")
    for width, bits in [(32, 8), (128, 16)]:
        # After the field lemma, parseIPv4 shifts octets into bits, while
        # parseIPv6 stores high then low bytes in increasing array order.
        family = "IPv4" if width == 32 else "IPv6"
        defs = f"(declare-const addr (_ BitVec {width}))"
        acc = f"(_ bv0 {width})"
        for i in reversed(range(0, width, bits)):
            word = f"((_ extract {i+bits-1} {i}) addr)"
            if bits == 16:
                word = f"(concat ((_ extract 15 8) {word}) ((_ extract 7 0) {word}))"
            acc = f"(bvor (bvshl {acc} (_ bv{bits} {width})) ((_ zero_extend {width-bits}) {word}))"
        check(family+" canonical field order / packing", "", "true", f"(= {acc} addr)", defs)
        check(family+" CIDR network/host partition incl. /0 and full width", "",
              f"(bvule prefix (_ bv{width} {width}))",
              """(and (= (bvand net host) zero) (= (bvor net host) ones)
                    (bvule (bvand addr net) addr) (bvule addr (bvor addr host)))""",
              defs+f"""
(declare-const prefix (_ BitVec {width}))
(define-fun zero () (_ BitVec {width}) (_ bv0 {width}))
(define-fun ones () (_ BitVec {width}) (bvnot zero))
(define-fun host () (_ BitVec {width}) (bvlshr ones prefix))
(define-fun net () (_ BitVec {width}) (bvshl ones (bvsub (_ bv{width} {width}) prefix)))""")
    # Any contiguous zero run selected by countZeros is safe to suppress.
    # 16 bytes, two per hextet. The suffix copy runs from high to low.
    defs = """
(declare-const ip (Array Int Int))
(define-fun size () Int (- 16 (* 2 len)))
(define-fun gap () Int (* 2 start))
(define-fun missing () Int (- 16 size))
(define-fun emitted ((j Int)) Int
   (select ip (ite (< j gap) j (+ j (* 2 len)))))
(define-fun expand ((j Int)) Int
   (ite (< j gap) (emitted j)
      (ite (< j (+ gap missing)) 0 (emitted (- j missing)))))
"""
    pre = """(and (<= 0 start 6) (<= 2 len 8) (<= (+ start len) 8)
          (<= 0 i 15) (=> (and (<= gap i) (< i (+ gap (* 2 len)))) (= (select ip i) 0)))"""
    check("IPv6 :: compression then expandIPv6Ellipsis byte round-trip", "start len i", pre,
          """(and (= (expand i) (select ip i)) (<= 0 gap size)
               (=> (<= gap i) (=> (< i size) (< i (+ i missing) 16))))""", defs)
    check("IPv6 mapped ::ffff: dotted suffix placement", "i",
          "(<= 0 i 3)", """(and (= (+ (- 4 2) i (- 16 (+ 4 2))) (+ 12 i))
                                 (<= (+ 7 15 11) 50))""")
    check("mutant one-byte ellipsis shift", "start len i",
          f"(and {pre} (>= i (+ gap missing)))",
          "(= (emitted (+ (- i missing) 1)) (select ip i))", defs, mutant=True)
    check("socket finite timeout, Dopra floor, backlog, linger and keepalive", "ns backlog",
          "(and (>= ns 0) (nat backlog) (> backlog 0))",
          """(and (<= 0 t M) (= (low t M) t) (<= 1 (high t 1) M)
               (<= 1 (low backlog 2147483646) 2147483646)
               (<= 1 (low (high sec 1) 4294967295) 4294967295)
               (= (= (low linger 65535) 0) (= ns 0))
               (= (= (low linger 2147483647) 0) (= ns 0))
               (<= 0 (low (div t 1000000) 4294967294) 4294967294))""",
          """(define-fun t () Int (low M ns))
             (define-fun sec () Int (div t 1000000000))
             (define-fun linger () Int (ite (= t 0) 0 (high 1 sec)))""")


def processes():
    # One transition per synchronized publication or close. The exit code is
    # arbitrary and immutable after exit, including a possible -1 status.
    defs = """
(define-fun mask () Int (+ (ite (= a 1) 1 0) (ite (= b 1) 2 0) (ite (= c 1) 4 0)))
(define-fun inv ((q Int) (owned Int) (reaps Int) (cache Int)) Bool
  (and (<= 0 q 7)
       (= owned (ite (<= 1 q 5) mask 0))
       (= reaps (ite (<= 5 q 6) 1 0))
       (= cache (ite (= reaps 1) status (- 1)))))
"""
    # 0 new, 1 setup, 2 live, 3 timed out, 4 exited, 5 reaped, 6 done, 7 failed.
    vs = "a b c q owned reaps cache status"
    valid = "(and (<= 0 a 3) (<= 0 b 3) (<= 0 c 3) (signed status))"
    check("Process init and redirect mask", vs, valid,
          "(and (inv 0 0 0 (- 1)) (<= 0 mask 7) (= (= mask 0) (and (distinct a 1) (distinct b 1) (distinct c 1))))", defs)
    steps = [
        ("spawn", "(= q 0)", "1 mask reaps cache"),
        ("setup commit", "(= q 1)", "2 owned reaps cache"),
        ("failed launch cleanup", "(<= q 1)", "7 0 reaps cache"),
        ("wait timeout keeps handles", "(<= 2 q 3)", "3 owned reaps cache"),
        ("natural exit or termination", "(<= 2 q 3)", "4 owned reaps cache"),
        ("publish wait result once", "(= q 4)", "5 owned (+ reaps 1) status"),
        ("close pipes / repeat wait", "(<= 5 q 6)", "6 0 reaps cache"),
        ("mutant double reap", "(= q 5)", "5 owned (+ reaps 1) status"),
        ("mutant timeout closes pipes", "(= q 2)", "3 0 reaps cache"),
    ]
    for label, guard, post in steps:
        check("Process "+label, vs, f"(and {valid} (inv q owned reaps cache) {guard})",
              f"(inv {post})", defs, mutant=label.startswith("mutant"))


def main():
    print(f"Z3 SMT-LIB timeout={TIMEOUT} ms per check")
    paths()
    buffers()
    addresses()
    processes()


if __name__ == "__main__":
    main()
