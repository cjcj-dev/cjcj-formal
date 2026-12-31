#!/usr/bin/env python3
"""Z3 proofs over mathematical lengths and UInt8 bit-vectors. No codec calls.

Each proof checks SAT of the domain, then UNSAT of the negated claim.
The SAT controls deliberately weaken a guard or break an update.
"""
import ctypes
import shutil
import subprocess

TIMEOUT = 15000
INT64 = 2**63 - 1
UINT32 = 2**32 - 1


def solve(script):
    if exe := shutil.which("z3"):
        return subprocess.run([exe, "-in", "-smt2"], text=True, input=script,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ImportError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)

    # Minimal installations can have the solver library without z3py or CLI.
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


class Suite:
    def __init__(self):
        self.script = [f"(set-option :timeout {TIMEOUT})"]
        self.expected = []

    def check(self, name, domain, claim, *, mutant=False):
        self.script.append(f"""
(push)
(assert {domain})
(check-sat)
(assert (not {claim}))
(check-sat)
(pop)""")
        self.expected.append((name, "sat" if mutant else "unsat"))

    def run(self):
        results = solve("\n".join(self.script)).split()
        if len(results) != 2 * len(self.expected):
            raise RuntimeError(f"unexpected Z3 output: {results}")
        for i, (name, expected) in enumerate(self.expected):
            pair = results[2*i:2*i+2]
            if pair != ["sat", expected]:
                raise AssertionError(f"{name}: expected sat/{expected}, got {pair}")
            print(f"[{'CONTROL' if expected == 'sat' else 'PASS'}] Z3 {expected}  {name}")


def alphabet(s, name, chars, ranges, exceptions):
    # Encoding uses a literal lookup. Decoding uses independent ASCII ranges.
    enc, dec = "255", "255"
    for i, c in enumerate(chars):
        enc = f"(ite (= x {i}) {ord(c)} {enc})"
    for lo, hi, start in ranges:
        dec = f"(ite (<= {ord(lo)} x {ord(hi)}) (+ (- x {ord(lo)}) {start}) {dec})"
    for c, v in exceptions:
        dec = f"(ite (= x {ord(c)}) {v} {dec})"
    e, d = f"enc{name}", f"dec{name}"
    s.script.append(f"""(define-fun {e} ((x Int)) Int {enc})
                       (define-fun {d} ((x Int)) Int {dec})""")
    s.check(name + " alphabet inverse", f"(<= 0 n {len(chars)-1})",
            f"(= ({d} ({e} n)) n)")
    norm = "(ite (<= 65 n 70) (+ n 32) n)" if name == "hex" else "n"
    s.check(name + " accepted ASCII normalizes", f"(and (<= 0 n 255) (< ({d} n) {len(chars)}))",
            f"(= ({e} ({d} n)) {norm})")


def encoding(s):
    alphabet(s, "base64", "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/",
             [("A", "Z", 0), ("a", "z", 26), ("0", "9", 52)], [("+", 62), ("/", 63)])
    alphabet(s, "hex", "0123456789abcdef",
             [("0", "9", 0), ("a", "f", 10), ("A", "F", 10)],
             [(c, 254) for c in " \t\r\n"])
    s.script.append("""
(define-fun groups ((x Int)) Int (+ (div x 3) (ite (= (mod x 3) 0) 0 1)))
(define-fun pad ((x Int)) Int (ite (= (mod x 3) 0) 0 (ite (= (mod x 3) 1) 2 1)))
(define-fun bytes ((x Int) (p Int)) Int (- (* 3 (div x 4)) p))
(define-sort B () (_ BitVec 8))
(declare-const a B) (declare-const b B) (declare-const c B) (declare-const d B)
(define-fun e0 ((x B)) B (bvlshr x #x02))
(define-fun e1 ((x B) (y B)) B (bvor (bvshl (bvand x #x03) #x04) (bvlshr y #x04)))
(define-fun e2 ((y B) (z B)) B (bvor (bvshl (bvand y #x0f) #x02) (bvlshr z #x06)))
(define-fun e3 ((z B)) B (bvand z #x3f))
(define-fun d0 ((x B) (y B)) B (bvor (bvshl x #x02) (bvlshr y #x04)))
(define-fun d1 ((y B) (z B)) B (bvor (bvshl y #x04) (bvlshr z #x02)))
(define-fun d2 ((z B) (w B)) B (bvor (bvshl z #x06) w))
(define-fun valid ((x B)) Bool (bvult x #x40))
(define-fun zero4 ((x B)) Bool (= (bvand x #x0f) #x00))
(define-fun valid2 ((x B)) Bool (= (bvand x #xc3) #x00))
(define-fun high ((x B)) B (bvlshr x #x04))
(define-fun low ((x B)) B (bvand x #x0f))
(define-fun pair ((x B) (y B)) B (bvor (bvshl x #x04) y))
""")
    s.check("base64 groups, padding and length inverse", "(>= n 0)", f"""
        (and (= (groups n) (div (+ n 2) 3)) (= (bytes (* 4 (groups n)) (pad n)) n)
             (<= 0 (pad n) 2) (= (<= (* 4 (groups n)) {INT64}) (<= n {3*(INT64//4)})))""")
    s.check("base64 decode allocation and final stores",
            "(and (<= 4 n %d) (= (mod n 4) 0) (<= 0 p 2))" % INT64, """
        (and (= (* 4 (groups (bytes n p))) n) (= (pad (bytes n p)) p)
             (< 0 (bytes n p) n) (= (bytes n p) (+ (* 3 (div (- n 4) 4)) (- 3 p))))""")
    s.check("base64 interior quartet guard", "true", """
        (= (= (bvand (bvor a b c d) #xc0) #x00)
           (and (valid a) (valid b) (valid c) (valid d)))""")
    s.check("base64 single pad rejects invalid or nonzero low bits", "true",
            "(= (valid2 c) (and (valid c) (= (bvand c #x03) #x00)))")
    # pad2/pad3 say the corresponding raw byte is '='. The table maps
    # '=' and every other non-alphabet byte to 255.
    s.script.append("(declare-const pad2 Bool) (declare-const pad3 Bool)")
    s.check("base64 final quartet admits exactly the three canonical forms",
            "(and (=> pad2 (= c #xff)) (=> pad3 (= d #xff)))", """
        (= (and (= (bvand (bvor a b) #xc0) #x00)
                (ite pad3 (ite pad2 (zero4 b) (valid2 c))
                     (= (bvand (bvor c d) #xc0) #x00)))
           (and (valid a) (valid b)
                (or (and (valid c) (valid d))
                    (and (valid c) (= (bvand c #x03) #x00) pad3)
                    (and (zero4 b) pad2 pad3))))""")
    s.check("base64 triplet and quartet loop cursors", "(and (>= i 0) (< i (div n 3)))", """
        (and (< (+ (* 3 i) 2) n) (< (+ (* 4 i) 3) (* 4 (groups n)))
             (<= (+ (* 3 i) 3) (bytes (* 4 (groups n)) (pad n))))""")
    for k in (1, 2, 3):
        y, z = ("b" if k >= 2 else "#x00"), ("c" if k == 3 else "#x00")
        # Zero extension represents sextets omitted in a padded quartet.
        s.check(f"base64 {k} byte decode(encode)", "true", f"""
        (let ((u (e0 a)) (v (e1 a {y})) (w (e2 {y} {z})) (t (e3 {z})))
         (and (valid u) (valid v) (valid w) (valid t)
              (= (d0 u v) a) (= (d1 v w) {y}) (= (d2 w t) {z})
              (=> (= {k} 1) (zero4 v)) (=> (= {k} 2) (valid2 w))))""")
        domain = ["(valid a)", "(valid b)", "(valid c)", "(valid d)"][:k+1]
        if k == 2:
            domain.append("(valid2 c)")
        if k == 1:
            domain.append("(zero4 b)")
        y, z = ("(d1 b c)" if k >= 2 else "#x00"), ("(d2 c d)" if k == 3 else "#x00")
        checks = ["(= (e0 x) a)", "(= (e1 x y) b)", "(= (e2 y z) c)", "(= (e3 z) d)"]
        s.check(f"base64 {k} byte canonical encode(decode)", "(and " + " ".join(domain) + ")",
                f"(let ((x (d0 a b)) (y {y}) (z {z})) (and {' '.join(checks[:k+1])}))")
    for name, guard, claim in [
        ("==", "(and (valid a) (valid b) (not (zero4 b)))", "(= b (e1 (d0 a b) #x00))"),
        ("=", "(and (valid b) (valid c) (not (valid2 c)))", "(= c (e2 (d1 b c) #x00))"),
    ]:
        s.check("base64 noncanonical " + name + " changes on re-encode", guard, f"(not {claim})")
        s.check("base64 omit tail mask " + name, guard, claim, mutant=True)

    s.check("hex length and allocation threshold", "(>= n 0)",
            f"(and (= (div (* n 2) 2) n) (= (<= (* n 2) {INT64}) (<= n {INT64//2})))")
    s.check("hex whitespace and pending high nibble cursor", "(and (<= 0 i n) (<= 0 p i))",
            """(and (<= (div p 2) (div n 2))
                    (=> (< i n) (<= (div (+ p 1) 2) (div n 2)))
                    (= p (+ (* 2 (div p 2)) (mod p 2))))""")
    s.script.extend(f"(declare-const {v} B)" for v in "efgh")
    s.check("hex eight-digit and pair fast paths reject any non-digit", "true", """
        (and (= (bvult (bvor a b c d e f g h) #x10)
                (and (bvult a #x10) (bvult b #x10) (bvult c #x10) (bvult d #x10)
                     (bvult e #x10) (bvult f #x10) (bvult g #x10) (bvult h #x10)))
             (= (= (bvand (bvor a b) #xf0) #x00)
                (and (bvult a #x10) (bvult b #x10))))""")
    s.check("hex decode(encode)", "true",
            "(and (bvult (high a) #x10) (bvult (low a) #x10) (= (pair (high a) (low a)) a))")
    s.check("hex canonical encode(decode)", "(and (bvult a #x10) (bvult b #x10))",
            "(and (= (high (pair a b)) a) (= (low (pair a b)) b))")
    s.check("hex swapped nibbles", "true", "(= (pair (low a) (high a)) a)", mutant=True)


def tar(s):
    # Trimming outside spaces/NULs leaves digits. Shorter unsigned fields
    # are equivalent to zero extension. The all-trimmed case has value 0.
    s.script.append("(declare-const octal (_ BitVec 64))")
    for width in (6, 7, 8, 11, 12):
        acc = "(_ bv0 64)"
        for j in reversed(range(width)):
            bits = f"(bvand (bvlshr octal (_ bv{3*j} 64)) (_ bv7 64))"
            digit = f"(bvadd (_ bv48 64) {bits})"
            acc = f"(bvadd (bvshl {acc} (_ bv3 64)) (bvsub {digit} (_ bv48 64)))"
        limit = 2**31-1 if width <= 8 else INT64
        s.check(f"tar {width} octal digits parse(encode) and fit",
                f"(bvult octal (_ bv{8**width} 64))",
                f"(and (= {acc} octal) (bvule {acc} (_ bv{limit} 64)))")
    s.check("tar ASCII octal digit and radix step", "(and (<= 0 n 8589934591) (<= 48 i 55))",
            """(let ((v (+ (* 8 n) (- i 48))))
                (and (= (div v 8) n) (= (+ 48 (mod v 8)) i) (< v 68719476736)))""")
    header = [f"h{i}" for i in range(512)]
    s.script.extend(f"(declare-const {v} Int)" for v in header)
    fields = header[148:156]
    actual = "(+ " + " ".join("32" if 148 <= i < 156 else v for i, v in enumerate(header)) + ")"
    expected = f"(- (+ {' '.join(header)} 256) (+ {' '.join(fields)}))"
    bounds = "(and " + " ".join(f"(<= 0 {v} 255)" for v in header) + ")"
    s.check("tar 512-byte sum with eight spaces fits six octal digits", bounds,
            f"(and (= {actual} {expected}) (<= 256 {actual} 128776) (< {actual} {8**6}))")
    s.check("tar one changed non-checksum byte detected",
            "(and (<= 0 i 255) (<= 0 p 255) (distinct i p) (<= 256 n 128776))",
            "(distinct n (+ (- n i) p))")
    s.check("tar include stored checksum byte", bounds, f"(= (+ {actual} (- h148 32)) {expected})",
            mutant=True)
    s.check("tar reader/writer padding, minimal aligned boundary", f"(<= 0 n {INT64})", """
        (let ((gap (- 512 (mod n 512))))
         (let ((r (mod gap 512)) (w (ite (= gap 512) 0 gap)))
          (and (= r w) (<= 0 r 511) (= (mod (+ n r) 512) 0)
               (= (+ n r) (* 512 (div (+ n 511) 512))))))""")
    s.check("tar omitted final modulo", "(and (>= n 0) (= (mod n 512) 0))",
            "(< (- 512 (mod n 512)) 512)", mutant=True)
    digits = "8"
    for k in range(7, 0, -1):
        digits = f"(ite (< x {10**k}) {k} {digits})"
    s.script.append(f"(define-fun digits ((x Int)) Int {digits})")
    s.check("PAX decimal length fixed point through 8 MiB", "(<= 4 n 8388608)", """
        (let ((current (+ n (digits n))))
         (let ((real (+ n (digits current))))
          (= real (+ n (digits real)))))""")


def streams(s):
    s.script.append(f"""
(define-fun chunk ((x Int)) Int (ite (> x {UINT32}) {UINT32} x))
(declare-const off Int) (declare-const cap Int) (declare-const cursor Int)
(declare-const ai Int) (declare-const ao Int) (declare-const avail Int)
(define-fun room () Int (chunk (- cap cursor)))
(define-fun took () Int (- avail ai))
(define-fun put () Int (- room ao))
""")
    s.check("zlib input/output chunks fit UInt32 and strictly advance", f"(and (<= 0 i) (< i n) (<= n {INT64}))",
            f"""(let ((k (chunk (- n i))))
                (and (<= 1 k {UINT32}) (< i (+ i k)) (<= (+ i k) n)
                     (=> (< (+ i k) n) (= k {UINT32}))))""")
    # Native contract for successful encode/decode calls, including END.
    step = f"""(and (<= 0 off n {INT64}) (<= 0 cursor) (< cursor cap) (<= cap {INT64})
                 (<= 0 ai avail {UINT32}) (<= (+ off avail) n) (<= 0 ao room))"""
    s.check("zlib avail_in/out differences, cursor bounds and conservation", step, f"""
        (and (<= 1 room {UINT32}) (<= 0 took avail) (<= 0 put room)
             (<= off (+ off took) n) (= (+ off took ai) (+ off avail))
             (<= cursor (+ cursor put) cap) (= (+ cursor put ao) (+ cursor room)))""")
    s.check("zlib OK decreases unconsumed input plus free output before drain",
            f"(and {step} (or (< ai avail) (< ao room)))", """
        (and (or (> took 0) (> put 0))
             (< (+ ai (- cap (+ cursor put))) (+ avail (- cap cursor)))
             (=> (= avail 0) (> put 0)))""")
    s.check("zlib non-progress allowed as OK", step, "(> (+ took put) 0)", mutant=True)
    s.check("zlib count avail_out as produced", step, "(= (+ cursor ao) (+ cursor put))", mutant=True)


def main():
    s = Suite()
    s.script.extend(f"(declare-const {v} Int)" for v in ("i", "n", "p"))
    encoding(s)
    tar(s)
    streams(s)
    s.run()


if __name__ == "__main__":
    main()
