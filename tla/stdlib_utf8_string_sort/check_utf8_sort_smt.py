#!/usr/bin/env python3
"""Counterexample queries for the Cangjie stdlib arithmetic kernels.

Run directly with Python 3 and either libz3, z3-solver or the Z3 executable.
Each theorem is checked by asking Z3 for a violation. Unknown is a failure.
"""
import ctypes as C
import shutil
import subprocess
from functools import reduce

TIMEOUT = 15000  # milliseconds per check-sat


def solver():
    # Use the same SMT-LIB input with distro libz3 and the Python wheel.
    try:
        import z3
    except ImportError:
        for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
            try:
                lib = C.CDLL(name)
                break
            except OSError:
                continue
        else:
            if not shutil.which("z3"):
                raise RuntimeError("Z3 required (libz3, z3-solver or z3 executable)")
            return lambda s: subprocess.check_output(["z3", "-in"], input=s, text=True).strip()

        ptr = C.c_void_p
        lib.Z3_mk_config.restype = ptr
        lib.Z3_mk_context.argtypes = [ptr]
        lib.Z3_mk_context.restype = ptr
        lib.Z3_del_config.argtypes = lib.Z3_del_context.argtypes = [ptr]
        lib.Z3_del_config.restype = lib.Z3_del_context.restype = None
        lib.Z3_eval_smtlib2_string.argtypes = [ptr, C.c_char_p]
        lib.Z3_eval_smtlib2_string.restype = C.c_char_p

        def run(s):
            cfg = lib.Z3_mk_config()
            ctx = lib.Z3_mk_context(cfg)
            lib.Z3_del_config(cfg)
            try:
                return lib.Z3_eval_smtlib2_string(ctx, s.encode()).decode().strip()
            finally:
                lib.Z3_del_context(ctx)
        return run
    return lambda s: z3.Z3_eval_smtlib2_string(z3.main_ctx().ref(), "(reset)\n" + s).strip()


def bv(n, bits=32):
    return f"(_ bv{n} {bits})"


def declare(name, bits):
    return f"(declare-const {name} (_ BitVec {bits}))\n"


def fold(op, xs):
    return reduce(lambda a, b: f"({op} {a} {b})", xs)


def both(*terms):
    return "(and " + " ".join(terms) + ")"


def between(x, a, b, bits=8):
    return both(f"(bvuge {x} {bv(a,bits)})", f"(bvule {x} {bv(b,bits)})")


def byte(x):
    return f"((_ extract 7 0) {x})"


def payload(x, mask):
    return f"((_ zero_extend 24) (bvand {x} {bv(mask,8)}))"


MIN = (0, 0, 0x80, 0x800, 0x10000)
MAX = (0, 0x7f, 0x7ff, 0xffff, 0x10ffff)
PREFIX = (0, 0, 0xc0, 0xe0, 0xf0)
MASK = (0, 127, 31, 15, 7)


def scalar(x, n):
    return both(between(x, MIN[n], MAX[n], 32),
                f"(not {between(x, 0xd800, 0xdfff, 32)})")


def encode(x, n):
    # char_extension.cj writeUtf8Unchecked, under its scalar precondition.
    if n == 1:
        return [byte(x)]
    out = []
    for i in range(n):
        prefix, mask = (PREFIX[n], MASK[n]) if i == 0 else (128, 63)
        shifted = f"(bvlshr {x} {bv(6*(n-i-1))})"
        out.append(byte(f"(bvor (bvand {shifted} {bv(mask)}) {bv(prefix)})"))
    return out


def decode(bs):
    n = len(bs)
    return fold("bvor", [f"(bvshl {payload(x, MASK[n] if i == 0 else 63)} {bv(6*(n-i-1))})"
                         for i, x in enumerate(bs)])


def accepts(bs, fast=False, mutant=False):
    """Lead dispatch plus string_common.cj guards, given n available bytes."""
    n, a = len(bs), bs[0]
    if n == 1:
        return f"(bvult {a} #x80)"
    b = bs[1]
    lead = between(a, PREFIX[n], (0, 0, 0xdf, 0xef, 0xf7)[n])
    if fast and n >= 3:  # checkUtf8Of*BytesWithoutException
        invalid = fold("bvor", [f"(bvxor {v} #x80)" for v in bs[1:]])
        cont = f"(= (bvand {invalid} #xc0) #x00)"
        if n == 3:
            return both(lead, cont, f"(=> (= {a} #xe0) (bvuge {b} #xa0))",
                        f"(=> (= {a} #xed) (bvult {b} #xa0))")
        return both(lead, cont, f"(bvule {a} #xf4)",
                    f"(=> (= {a} #xf0) (bvuge {b} #x90))",
                    f"(=> (= {a} #xf4) (bvult {b} #x90))")
    cont = both(*(f"(= (bvand {v} #xc0) #x80)" for v in bs[1:]))
    if n == 2:
        return both(lead, cont, f"(distinct (bvand {a} #x1e) #x00)")
    if n == 3:
        return both(lead, cont,
                    f"(=> (= (bvand {a} #x0f) #x00) (distinct (bvand {b} #x20) #x00))",
                    "true" if mutant else
                    f"(=> (= (bvand {a} #x0f) #x0d) (= (bvand {b} #x20) #x00))")
    return both(lead, cont, f"(bvule (bvand {a} #x07) #x04)",
                f"(=> (= (bvand {a} #x07) #x00) (distinct (bvand {b} #x30) #x00))",
                f"(=> (= (bvand {a} #x07) #x04) (= (bvand {b} #x30) #x00))")


def utf8(check):
    for n in range(1, 5):
        bs = list("abcd"[:n])
        dec = decode(bs)
        enc = encode("x", n)
        decl = declare("x", 32) + "".join(declare(b, 8) for b in bs)
        valid = accepts(bs)
        # Independent RFC 3629 specification: prefix shape and minimal
        # scalar range. Concat extracts payload bits without shift/OR.
        width = (0, 7, 5, 4, 3)[n]
        slices = [f"((_ extract {width-1} 0) a)"] + [
            f"((_ extract 5 0) {b})" for b in bs[1:]]
        ref = f"((_ zero_extend {32-width-6*(n-1)}) {fold('concat', slices)})"
        shape = both(f"(= (bvand a {bv(255 ^ MASK[n],8)}) {bv(PREFIX[n],8)})",
                     *(between(b, 128, 191) for b in bs[1:]))
        rfc = both(shape, scalar(ref, n))
        tag = f"UTF-8/{n}"
        check(tag + " both validators iff RFC 3629", decl,
              both(f"(= {valid} {rfc})", f"(= {accepts(bs, True)} {rfc})"))
        check(tag + " scalar -> bytes -> scalar", decl,
              f"(=> {scalar('x', n)} {both(accepts(enc), f'(= {decode(enc)} x)')})")
        same = both(*(f"(= {x} {y})" for x, y in zip(encode(dec, n), bs)))
        check(tag + " bytes -> scalar -> bytes", decl,
              f"(=> {valid} {both(scalar(dec,n), f'(= {dec} {ref})', same)})")
        if n > 1:
            check(tag + " reject overlong", decl,
                  f"(=> {valid} (bvuge {dec} {bv(MIN[n])}))")
        if n == 3:
            good = f"(not {between(dec, 0xd800, 0xdfff, 32)})"
            check(tag + " reject surrogate", decl, f"(=> {valid} {good})")
            check("missing ED guard", decl, f"(=> {accepts(bs, mutant=True)} {good})", True)
        if n == 4:
            check(tag + " reject > U+10FFFF", decl,
                  f"(=> {valid} (bvule {dec} #x0010ffff))")


def search(check):
    # start+len <= size <= Int64.Max, written without a wrapping sum.
    decl = "".join(declare(x, 64) for x in ("s", "len", "size", "l", "r", "cut"))
    decl += """
    (define-fun end () (_ BitVec 64) (bvadd s len))
    (define-fun gap () (_ BitVec 64) (bvsub r l))
    (define-fun m () (_ BitVec 64) (bvadd l (bvashr gap (_ bv1 64))))
    (define-fun next () (_ BitVec 64) (bvadd m (_ bv1 64)))
    """
    init = both("(bvule size #x7fffffffffffffff)", "(bvule s size)",
                "(bvule len (bvsub size s))")
    check("binary search initial interval", decl,
          f"(=> {init} (and (bvule s end) (bvule end size)))")
    live = both("(bvule r #x7fffffffffffffff)", "(bvult l r)")
    check("binary search read in bounds", decl,
          f"(=> {live} (and (bvule l m) (bvult m r) (bvule next r)))")
    # A sorted comparator partitions the range at cut (first > point
    # for GT, first >= point for LT). The right branch means m < cut.
    for left, right, test in [("l", "m", "(bvule cut m)"),
                              ("next", "r", "(bvult m cut)"),
                              ("m", "r", "(bvult m cut)")]:
        pre = both(live, "(bvule l cut)", "(bvule cut r)", test)
        post = both(f"(bvule l {left})", f"(bvule {left} cut)",
                    f"(bvule cut {right})", f"(bvule {right} r)",
                    f"(bvult (bvsub {right} {left}) gap)")
        check(f"binary search [{left},{right}) preserves cut and shrinks",
              decl, f"(=> {pre} {post})", left == "m")
    check("binary search exit", decl,
          "(=> (and (bvule l cut) (bvule cut r) (not (bvult l r))) (= l cut))")


def endian(check):
    # Signed wrappers preserve the low bits via same-width unsigned casts.
    for w in (1, 2, 4, 8):
        bits = 8 * w
        buf = [f"b{i}" for i in range(w)]
        decl = declare("x", bits) + "".join(declare(b, 8) for b in buf)
        for little in (False, True):
            shifts = [bv(8 * (i if little else w-1-i), 64) for i in range(w)]

            def write(x):
                wide = f"((_ zero_extend {64-bits}) {x})"
                return [byte(f"(bvlshr {wide} {s})") for s in shifts]

            def read(data):
                val = fold("bvor", [f"(bvshl ((_ zero_extend 56) {b}) {s})"
                                    for b, s in zip(data, shifts)])
                return f"((_ extract {bits-1} 0) {val})"

            layout = fold("concat", buf[::-1] if little else buf)
            same = both(*(f"(= {a} {b})" for a, b in zip(write(read(buf)), buf)))
            check(f"{bits}-bit {'LE' if little else 'BE'} layout and two inverses", decl,
                  both(f"(= {read(buf)} {layout})", f"(= {read(write('x'))} x)", same))
            if w == 2 and little:
                check("reversed byte indices", decl, f"(= {read(buf[::-1])} {layout})", True)


def boundaries(check):
    decl = "".join(f"(declare-const {x} Int)\n" for x in ("n", "i", "k", "u"))
    check("UTF-8 read guard excludes truncation", decl, """
        (=> (and (<= 0 i n 4294967295) (<= 1 k 4))
            (and (= (<= (+ i k) n) (<= k (- n i)))
                 (< (+ i k) 9223372036854775807)))""")
    check("indexOf last candidate and split cursor", decl, """
        (=> (and (<= 0 i) (<= 1 k n 4294967295) (<= i (- n k)))
            (and (<= i (+ i k -1)) (< (+ i k -1) n)
                 (< i (+ i k)) (<= (+ i k) n)))""")
    check("closed substring normalization and slice length", decl, """
        (=> (and (<= 0 i n 4294967295) (<= (- 9223372036854775808) k 9223372036854775807))
            (let ((end (ite (= k 9223372036854775807) (- 9223372036854775808) (+ k 1))))
                (and (= (<= i end n) (<= i (+ k 1) n))
                     (=> (<= i end n) (<= 0 (- end i) (- n i))))))""")
    # q and r characterize UInt32.Max / n and its remainder. Compare in
    # mathematical integers to detect overflow before the source multiplies.
    check("repeat division guard iff product fits UInt32",
          decl + "(declare-const q Int) (declare-const r Int)", """
        (=> (and (<= 1 n 4294967295) (<= 0 k 9223372036854775807)
                 (<= 0 r) (< r n) (= 4294967295 (+ (* n q) r)))
            (= (<= k q) (<= (* n k) 4294967295)))""")
    check("repeat prefix copy progress and non-overlap", decl, """
        (=> (and (< 0 u n) (<= n 4294967295))
            (let ((count (ite (< u (- n u)) u (- n u))))
                 (and (<= 1 count u) (< u (+ u count)) (<= (+ u count) n))))""")


def main():
    run = solver()
    counts = [0, 0]

    def check(name, declarations, theorem, mutant=False):
        query = f"(set-option :timeout {TIMEOUT})\n{declarations}\n(assert (not {theorem}))\n(check-sat)"
        result = run(query)
        if result != ("sat" if mutant else "unsat"):
            if result == "sat":
                result = run(query + "\n(get-model)")
            raise AssertionError(f"{name}: {result}")
        counts[mutant] += 1
        print(f"[{'NEG' if mutant else 'PASS'}] {name} ({result})")

    for group in (utf8, search, endian, boundaries):
        group(check)
    print(f"[PASS] Z3: {counts[0]} proofs, {counts[1]} SAT negative controls")


if __name__ == "__main__":
    main()
