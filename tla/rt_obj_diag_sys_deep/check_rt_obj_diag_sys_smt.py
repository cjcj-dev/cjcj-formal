#!/usr/bin/env python3
"""Standalone Z3 obligations. No runtime execution, pip, or SMT scratch files.

Use mathematical integers for widened operations, actual bit vectors for
wrapping, masking and narrowing. Each lemma first checks that its guard is
satisfiable. A proof needs UNSAT for the negation. Mutants require SAT.
"""
import ctypes as C
from functools import lru_cache
from pathlib import Path
import sys

sys.dont_write_bytecode = True
TIMEOUT = 15000
U = 2**64 - 1
I = 2**63 - 1
D = 2**32 - 1
LIMIT = I - 7
NS = 10**9


@lru_cache(maxsize=1)
def library():
    # The base image ships libz3 without the Python bindings or CLI.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            return C.CDLL(name)
        except OSError:
            pass
    import z3
    directory = Path(z3.__file__).resolve().parent / "lib"
    return C.CDLL(str(next(path for path in directory.glob("*z3*")
                           if path.suffix in (".so", ".dll", ".dylib"))))


def evaluate(script):
    lib = library()
    ptr, string = C.c_void_p, C.c_char_p

    def api(name, ret, *args):
        fn = getattr(lib, 'Z3_' + name)
        fn.restype, fn.argtypes = ret, args
        return fn

    cfg = api("mk_config", ptr)()
    ctx = api("mk_context", ptr, ptr)(cfg)
    api("del_config", None, ptr)(cfg)
    try:
        run = api("eval_smtlib2_string", string, ptr, string)
        return run(ctx, script.encode()).decode().split()
    finally:
        api("del_context", None, ptr)(ctx)


def vars_of(names, width=0):
    sort = f"(_ BitVec {width})" if width else "Int"
    return "".join(f"(declare-const {n} {sort})\n" for n in names.split())


def bv(n, width=64):
    return f"(_ bv{n} {width})"


def check(name, names, guard, goal, *, defs="", width=0, mutant=False):
    script = f"""(set-option :timeout {TIMEOUT})
    {vars_of(names, width)}
    {defs}
    (assert {guard})
    (check-sat)
    (assert (not {goal}))
    (check-sat)"""
    got = evaluate(script)
    expected = ["sat", "sat" if mutant else "unsat"]
    if got != expected:
        raise RuntimeError(f"{name}: expected {expected}, Z3 returned {got}")
    print("[NEG] SAT" if mutant else "[SMT] UNSAT", name)


def layout():
    check("StateWord 48+16 encode, split decode, halfword RMW", "a t b",
          """(and (distinct a #x0000000000000000)
                  (= (bvand a #xffff000000000007) #x0000000000000000))""",
          """(and (= (bvand a state) zero)
                  (= (bvor (bvand word #x00000000ffffffff)
                           (bvshl (bvand (bvlshr word (_ bv32 64)) #x000000000000ffff)
                                  (_ bv32 64))) a)
                  (= (bvlshr word (_ bv48 64)) (bvand t #x000000000000ffff))
                  (= (bvand (bvor word inv) low) a)
                  (= (bvand (bvand word (bvnot inv)) low) a)
                  (= (bvand (bvor word inv) (bvnot inv)) (bvand word (bvnot inv)))
                  (= (bvand (bvor (bvand b low) state) (bvnot low)) state)
                  (= (bvand (bvor word inv) inv) #x0004000000000000))""", width=64,
          defs="""(define-fun zero () (_ BitVec 64) (_ bv0 64))
                  (define-fun low () (_ BitVec 64) #x0000ffffffffffff)
                  (define-fun inv () (_ BitVec 64) (bvshl (_ bv4 64) (_ bv48 64)))
                  (define-fun state () (_ BitVec 64) (bvshl t (_ bv48 64)))
                  (define-fun word () (_ BitVec 64) (bvor a state))""")
    check("mutated state shift 47 overlaps TypeInfo", "a", "true",
          "(= (bvand (bvshl a (_ bv47 64)) #x0000ffffffffffff) (_ bv0 64))",
          width=64, mutant=True)

    # Check every field at every legal base. The runner also checks these
    # offsets against TI32_* and TI64_* in the selected checkout.
    for bits, offsets in TI.items():
        align = bits // 8
        widths = [align, 1, 1, 2, 4, align, 4, 1, 1, 2] + [align]*8
        goals = [f"(and (= (mod (+ base {off}) {w}) 0) (<= (+ base {off} {w}) (+ base {end})))"
                 for off, end, w in zip(offsets, offsets[1:], widths)]
        check(f"TI{bits} field alignment, separation and extent", "base",
              f"(and (> base 0) (= (mod base {align}) 0) (<= base {2**bits-offsets[-1]}))",
              "(and " + " ".join(goals) + ")")

    check("object header and UInt32 instance rounding", "n",
          f"(and (<= 0 n {D}))", f"""(and (<= 8 size {D+1})
          (= (mod size 8) 0) (<= raw size (+ raw 7)) (<= (+ raw 8) {U}))""",
          defs="""(define-fun raw () Int (ite (< n 8) 8 n))
                  (define-fun size () Int (* 8 (div (+ raw 7) 8)))""")
    check("rtApiAlignUp8 overflow sentinel", "n", f"(<= 1 n {U})",
          f"""(ite (> n {U-7}) (= out 0)
             (and (<= n out {U}) (< (- out n) 8) (= (mod out 8) 0)))""",
          defs=f"""(define-fun rem8 () Int (mod n 8))
            (define-fun add8 () Int (- 8 rem8))
            (define-fun out () Int (ite (= rem8 0) n
               (ite (> n (- {U} add8)) 0 (+ n add8))))""")
    # Integer quotient in calculateArrayByteSize is evaluated only if w>0.
    check("RawArray accepted nonzero width, multiply and add", "n w m",
          f"""(and (<= 16 m {U}) (<= 0 n {I}) (<= 1 w {D})
                   (< n (div (- m 16) w)))""",
          f"(and (<= 0 (* n w) {U}) (< (+ 16 (* n w)) m))")
    check("RawArray negative, zero width and managed sentinel", "n w",
          f"(and (<= (- {I+1}) n {I}) (<= 0 w {D}))",
          f"""(and (=> (< n 0) (= out {LIMIT}))
              (=> (and (>= n 0) (= w 0)) (= out 16))
              (=> (= out {LIMIT}) (> out 2097152)))""",
          defs=f"""(define-fun out () Int (ite (< n 0) {LIMIT} (ite (= w 0) 16
            (ite (>= n (div {LIMIT-16} w)) {LIMIT} (+ 16 (* n w))))))""")
    check("RawArray element span for arbitrary component width", "n w idx",
          f"""(and (<= 0 idx) (< idx n) (<= n {I}) (<= 1 w {D})
              (<= (* n w) {LIMIT-16}))""",
          f"(<= 16 (+ 16 (* idx w)) (+ 16 (* idx w) w) (+ 16 (* n w)) {LIMIT})")
    check("RawArray aligned element stride", "w idx",
          f"(= (bvand w {bv(7)}) {bv(0)})",
          f"(= (bvand (bvadd {bv(16)} (bvmul w idx)) {bv(7)}) {bv(0)})", width=64)
    check("RawArray accepted extent, alignment and last byte", "payload base",
          f"""(and (<= 0 payload {LIMIT-17}) (> base 0) (= (mod base 8) 0)
              (<= base (- {U} aligned)))""",
          f"""(and (<= (+ 16 payload) aligned {LIMIT}) (= (mod (+ base 16) 8) 0)
              (= (mod aligned 8) 0) (<= (+ base 8 8 payload) (+ base aligned) {U}))""",
          defs="(define-fun aligned () Int (* 8 (div (+ 23 payload) 8)))")
    # zMulCheckedU64: after the high-high rejection only one cross term
    # survives. Split the nonlinear product proof from the carry check.
    check("ZGC RawArray limb products and cross term", "ah al bh bl",
          f"""(and (<= 0 ah {D}) (<= 0 al {D}) (<= 0 bh {D}) (<= 0 bl {D})
                   (or (= ah 0) (= bh 0)))""",
          f"""(and (<= 0 mid {U}) (<= 0 (* al bl) {U})
            (= (* (+ (* ah {D+1}) al) (+ (* bh {D+1}) bl))
               (+ (* mid {D+1}) (* al bl))))""",
          defs="(define-fun mid () Int (+ (* ah bl) (* al bh)))")
    check("ZGC RawArray carry detection, payload limit and zAlign", "lo mid",
          f"(and (<= 0 lo {U}) (<= 0 mid {D}) (>= prod lo) (<= prod {LIMIT-24}))",
          f"""(and (= prod full) (<= (+ 16 full) size {LIMIT})
                   (= (mod size 8) 0) (<= (+ 24 full) {U}))""",
          defs=f"""(define-fun full () Int (+ lo (* mid {D+1})))
            (define-fun prod () Int (mod full {U+1}))
            (define-fun size () Int (* 8 (div (+ 23 prod) 8)))""")
    check("String byte RawArray hash, word comparison and tail", "len i base",
          f"""(and (<= 0 len {LIMIT-24}) (<= 0 i len) (> base 0)
                (= (mod base 8) 0) (<= (+ base size) {U}))""",
          f"""(and (<= (+ 16 len) size {LIMIT}) (= (mod size 8) 0)
            (<= (+ i 8) {U}) (<= (+ base 8 8) end)
            (=> (< i len) (< (+ base 16 i) end))
            (=> (and (= (mod i 8) 0) (<= (+ i 8) len))
                (and (= (mod (+ base 16 i) 8) 0) (<= (+ base 16 i 8) end))))""",
          defs="""(define-fun size () Int (* 8 (div (+ 23 len) 8)))
                  (define-fun end () Int (+ base size))""")
    check("String dedup probe after wrapping add", "h p", "(bvult p (_ bv32 64))",
          "(bvule (bvadd (bvmul idx (_ bv16 64)) (_ bv16 64)) (_ bv65536 64))",
          defs="(define-fun idx () (_ BitVec 64) (bvand (bvadd h p) (_ bv4095 64)))", width=64)
    check("mutated unchecked RawArray product", "n w",
          f"(and (<= 0 n {I}) (<= 1 w {D}))", f"(<= (+ 16 (* n w)) {U})", mutant=True)


TI = {
    64: [0,8,9,10,12,16,24,28,29,30,32,40,48,56,64,72,80,88,96],
    32: [0,4,5,6,8,12,16,20,21,22,24,28,32,36,40,44,48,52,56],
}

def diagnostic():
    for op, bound in (("reserve", "(< i 1024)"), ("stop scan/read", "(< i (ite (> raw 1024) 1024 raw))")):
        check(f"sample {op} data, tag and committed mask", "i raw base",
              f"""(and (<= 0 raw {U}) (<= 0 i {U}) {bound}
                   (<= 1 base {U-24576}) (= (mod base 8) 0))""",
              f"""(and (<= base entry (+ entry 16) (+ base 16384) tag (+ tag 8)
                             (+ base 24576) {U})
                   (= (mod entry 8) 0) (= (mod tag 8) 0)
                   (<= 0 (div i 64) 15) (<= 0 (mod i 64) 63)
                   (= i (+ (* 64 (div i 64)) (mod i 64))))""",
              defs="""(define-fun entry () Int (+ base (* i 16)))
                      (define-fun tag () Int (+ base 16384 (* i 8)))""")
    check("stack-private diagnostic header kind and magic", "kind",
          "(bvule kind (_ bv255 64))",
          """(and (= (bvand header #x000000ffffffffff) #x0000000147444a43)
                  (= (bvlshr header (_ bv40 64)) kind))""", width=64,
          defs="""(define-fun header () (_ BitVec 64)
                      (bvor #x0000000147444a43 (bvshl kind (_ bv40 64))))""")
    check("session generation skips zero even on wrap", "s", "true",
          f"(and (distinct out {bv(0)}) (distinct out s))", width=64,
          defs=f"""(define-fun next () (_ BitVec 64) (bvadd s {bv(1)}))
               (define-fun out () (_ BitVec 64) (ite (= next {bv(0)}) {bv(1)} next))""")
    check("mask set/test cannot select another slot", "i j",
          "(and (bvult i (_ bv1024 64)) (bvult j (_ bv1024 64)))",
          """(= (= i j) (and (= (bvlshr i (_ bv6 64)) (bvlshr j (_ bv6 64)))
              (distinct (bvand (bit i) (bit j)) (_ bv0 64))))""", width=64,
          defs="""(define-fun bit ((x (_ BitVec 64))) (_ BitVec 64)
                       (bvshl (_ bv1 64) (bvand x (_ bv63 64))))""")
    check("committed count induction and serialized size", "n i c keep",
          "(and (<= 0 c i) (< i n) (<= n 1024) (<= 0 keep 1))",
          "(and (<= (+ c keep) (+ i 1) n) (<= (+ 24 8 (* 16 (+ c keep))) 16416))")
    check("diagWrite partial progress preserves end address", "base total remn written",
          f"""(and (> base 0) (<= 1 written remn total) (<= (+ base total) {U}))""",
          f"""(and (<= base cur) (< cur (+ cur written)) (<= (+ cur written) {U})
              (<= 0 (- remn written)) (< (- remn written) remn)
              (= (+ cur written (- remn written)) (+ base total)))""",
          defs="(define-fun cur () Int (- (+ base total) remn))")
    check("unwind filtered step, PC adjustment and trace triple", "requested n steps ret",
          f"""(and (<= 1 requested {I}) (<= 0 n steps) (< steps 256)
              (< n (ite (> requested 64) 64 requested)) (<= 1 ret {U}))""",
          """(and (<= 0 (- ret 1)) (< (- ret 1) ret) (<= (+ steps 1) 256)
                (<= (+ n 1) 64) (<= (+ (* n 8) 8) 512)
                (<= (+ 128 (* n 8) 8) 640)
                (<= (+ (* n 24) 16 8) (* requested 24)) (<= (+ (* n 24) 24) 1536))""")
    check("frame-chain link alignment and strict bounded stride", "fp nxt",
          f"""(and (<= 1 fp {U-15}) (= (mod fp 8) 0)
               (< fp nxt) (<= nxt {U}) (= (mod nxt 8) 0)
               (<= (- nxt fp) 16777216))""",
          f"(and (<= (+ fp 8) nxt) (<= (+ fp 8 7) {U}) (<= 8 (- nxt fp) 16777216))")
    check("stackmap row bisection and line field extent", "left right count row off width",
          f"""(and (<= 0 left right) (< right count) (<= count {D})
               (<= 32 off) (> width 0) (<= (+ off width) row 1024))""",
          f"""(and (<= left mid right) (< (+ mid 1) {D+1})
              (=> (> mid 0) (<= 0 (- mid 1)))
              (<= (+ (* mid row) off width) (* count row) {U}))""",
          defs="(define-fun mid () Int (+ left (div (- right left) 2)))")
    check("ehCopyCStr and strPoolDecode reserve terminator", "cap len pos base",
          f"""(and (<= 1 cap {I}) (<= 0 len {U}) (<= 0 pos {I})
                  (<= 1 base) (<= (+ base cap) {U}))""",
          """(and (<= 0 copied len) (< (+ base copied) (+ base cap))
               (=> (< pos (- cap 1)) (< (+ pos 1) cap))
               (=> (>= len cap) (= copied (- cap 1))))""",
          defs="(define-fun copied () Int (ite (< len (- cap 1)) len (- cap 1)))")
    check("symbolication class/method split before parenthesis", "sep width paren len",
          f"(and (<= 0 sep) (<= 1 width 2) (<= (+ sep width) paren len {U}))",
          f"(and (<= 0 (+ sep width) {U}) (<= 0 (- len (+ sep width)) len))")
    check("mutated slot acceptance at capacity", "i", "(<= 0 i 1024)",
          "(<= (+ 16384 (* i 8) 8) 24576)", mutant=True)
    check("mutated truncation with no NUL space", "len cap", "(<= 1 cap len)",
          "(< (ite (< len cap) len cap) cap)", mutant=True)


def clocks():
    check("KernelTimespec.fromNanos and monotonic round trip", "t", f"(<= 0 t {U})",
          f"""(and (<= 0 (div t {NS}) {I}) (<= 0 (mod t {NS}) 999999999)
             (= (+ (* (div t {NS}) {NS}) (mod t {NS})) t))""")
    check("successful representable monotonic reads preserve order", "s t a b",
          f"""(and (<= 0 s t {U//NS}) (<= 0 a 999999999) (<= 0 b 999999999)
             (or (< s t) (<= a b)) (=> (= t {U//NS}) (<= b {U%NS})))""",
          f"(<= 0 (* s {NS}) (+ (* s {NS}) a) (+ (* t {NS}) b) {U})")
    for unit, frac, title in [(NS, "n", "Darwin/Windows timed wait"),
                              (1000, "(div (+ n 999999) 1000000)", "Windows Sleep")]:
        check(title + " saturating conversion", "s n",
              f"(and (<= 0 s {I}) (<= 0 n 999999999))",
              f"""(and (= out (ite (> full {U}) {U} full)) (<= 0 out {U})
                  (=> (or (> s 0) (> n 0)) (> out 0)))""",
              defs=f"""(define-fun whole () Int (* s {unit}))
                (define-fun full () Int (+ whole {frac}))
                (define-fun out () Int (ite (> s {U//unit}) {U}
                  (ite (>= {frac} (- {U} whole)) {U} full)))""")
    check("Windows finite WaitOnAddress ceil and INFINITE sentinel", "t",
          f"(<= 0 t {U})",
          f"""(and (= (= ms {D}) (= t 0)) (=> (> t 0) (<= 1 ms {D-1}))
                   (=> (<= 1 t {(D-1)*10**6})
                       (and (< (* (- ms 1) 1000000) t) (<= t (* ms 1000000)))))""",
          defs=f"""(define-fun rounded () Int (+ (div t 1000000) (ite (= (mod t 1000000) 0) 0 1)))
            (define-fun ms () Int (ite (= t 0) {D} (ite (>= rounded {D}) {D-1} rounded)))""")
    check("Windows Sleep finite chunk progress", "left", f"(<= 1 left {U})",
          f"(and (<= 1 chunk {D-1}) (<= 0 (- left chunk)) (< (- left chunk) left))",
          defs=f"(define-fun chunk () Int (ite (> left {D-1}) {D-1} left))")
    check("Windows FILETIME epoch and 100ns scaling", "ticks", f"(<= 0 ticks {U})",
          f"""(and (<= 0 (div x 10000000) {I}) (<= 0 (* 100 (mod x 10000000)) 999999999)
              (= (+ (* 10000000 (div x 10000000)) (mod x 10000000)) x))""",
          defs="""(define-fun x () Int (ite (< ticks 116444736000000000) 0
                        (- ticks 116444736000000000)))""")
    check("Windows QPC safe-frequency fractional nanoseconds", "r f",
          f"(and (<= 0 r) (< r f) (<= f {I//NS+1}))",
          f"(and (<= (* r {NS}) {I}) (<= 0 (div (* r {NS}) f) 999999999))")
    # q,r and k,z are quotient/remainder witnesses for ticks/den
    # and (r*num)/den. The final mathematical result must fit UInt64.
    check("Darwin Mach split scaling equals floor without intermediate overflow",
          "ticks num den q r k z",
          f"""(and (<= 0 ticks {U}) (<= 1 num {D}) (<= 1 den {D})
                 (<= 0 r) (< r den) (<= 0 z) (< z den) (>= q 0) (>= k 0)
                 (= ticks (+ (* q den) r)) (= (* r num) (+ (* k den) z))
                 (<= (+ (* q num) k) {U}))""",
          f"""(and (<= (* r num) {U}) (<= (* q num) {U})
                 (= (* ticks num) (+ (* (+ (* q num) k) den) z)))""")
    check("mutated floor wait can become zero", "t", "(<= 1 t 999999)",
          "(> (div t 1000000) 0)", mutant=True)


def system():
    check("Linux/OHOS SysResult signed errno band", "x", "true",
          """(and (= err (bvuge x #xfffffffffffff001))
                (=> err (and (bvuge (bvneg x) (_ bv1 64))
                             (bvule (bvneg x) (_ bv4095 64)))))""",
          defs="""(define-fun err () Bool
                     (and (bvslt x (_ bv0 64)) (bvsge x (bvneg (_ bv4095 64)))))""", width=64)
    for os, normalize, maxerr in [
        ("Darwin", "(ite (= e 35) 11 (ite (= e 60) 110 (ite (= e 78) 38 bounded)))", I),
        ("Windows", "bounded", D)]:
        check(os + " failure normalization remains in SysResult band", "e",
              f"(<= (- {maxerr}) e {maxerr})" if os == 'Darwin' else f"(<= 0 e {maxerr})",
              f"(<= (- 4095) (- {normalize}) (- 1))",
              defs="(define-fun bounded () Int (ite (<= 1 e 4095) e 5))")
    for os, bits, last in [("Darwin", 32, 31), ("Linux/OHOS", 64, 64)]:
        check(os + " sigset index", "sig", f"(<= 1 sig {last})",
              f"(and (= (div (- sig 1) {bits}) 0) (<= 0 (mod (- sig 1) {bits}) {bits-1}))")
        check(os + " signal add/delete preserve all other bits", "x bit",
              f"(bvult bit {bv(last,bits)})",
              f"""(and (distinct mask {bv(0,bits)}) (= (bvand added mask) mask)
                  (= (bvand deleted mask) {bv(0,bits)})
                  (= (bvand added (bvnot mask)) deleted)
                  (= (bvor deleted mask) added))""", width=bits,
              defs=f"""(define-fun mask () (_ BitVec {bits}) (bvshl {bv(1,bits)} bit))
                (define-fun added () (_ BitVec {bits}) (bvor x mask))
                (define-fun deleted () (_ BitVec {bits}) (bvand x (bvnot mask)))""")
    check("Windows VEH fault address uses declared parameters", "n",
          f"(<= 0 n {D})", "(and (= (mod off 8) 0) (<= (+ off 8) (+ 32 (* n 8))))",
          defs="(define-fun off () Int (ite (>= n 2) 40 16))")
    check("Windows mapping length/offset high-low round trip", "x", "true",
          "(= x (concat ((_ extract 63 32) x) ((_ extract 31 0) x)))", width=64)
    check("OHOS 48-bit PAC strip preserves aligned virtual address", "ptr",
          "(= (bvand ptr (_ bv7 64)) (_ bv0 64))",
          """(and (= (bvand va #xffff000000000007) (_ bv0 64))
                  (= ((_ extract 47 0) va) ((_ extract 47 0) ptr)))""", width=64,
          defs="(define-fun va () (_ BitVec 64) (bvand ptr #x0000ffffffffffff))")
    check("OHOS advisory retry and Darwin hint mismatch cleanup", "hint got",
          f"(and (<= 1 hint {U}) (<= 1 got {U}))",
          "(and (or (= out hint) (= out 0)) (= (= out 0) release))",
          defs="""(define-fun release () Bool (distinct got hint))
                  (define-fun out () Int (ite release 0 got))""")
    for page in (4096, 16384):
        mask = bv(page-1)
        check(f"Darwin {page} page rounding and reserve overflow guard", "n",
              "(distinct n (_ bv0 64))",
              f"""(and (= (bvand aligned {mask}) (_ bv0 64))
                 (= (bvult aligned n) (bvugt n {bv(U-page+1)}))
                 (ite (bvult aligned n) (= aligned (_ bv0 64))
                     (bvult (bvsub aligned n) {bv(page)})))""", width=64,
              defs=f"(define-fun aligned () (_ BitVec 64) (bvand (bvadd n {mask}) (bvnot {mask})))")
    # Applies also to mappings where the OS supplies rounding. Enumerate
    # every 32-bit power-of-two page size >= 4K via a symbolic bit mask.
    check("mmap base, page end and guard subrange cannot wrap", "p base n",
          f"""(and (bvuge p {bv(4096)}) (bvule p {bv(D)})
             (= (bvand p mask) {bv(0)}) (= (bvand base mask) {bv(0)})
             (distinct n {bv(0)}) (bvule n (bvand (bvnot base) (bvnot mask))))""",
          f"""(and (bvuge end base) (bvuge end (bvadd base n))
                  (= (bvand end mask) {bv(0)})
                  (bvult (bvsub (bvsub end base) n) p)
                  (bvuge (bvsub end p) base))""", width=64,
          defs=f"""(define-fun mask () (_ BitVec 64) (bvsub p {bv(1)}))
                  (define-fun end () (_ BitVec 64)
                     (bvadd base (bvand (bvadd n mask) (bvnot mask))))""")
    check("mutated mmap guard checks only the unrounded end", "n",
          f"(and (bvugt n {bv(0)}) (bvule n {bv(U-4096)}))",
          f"""(bvuge (bvadd {bv(4096)}
                        (bvand (bvadd n {bv(4095)}) (bvnot {bv(4095)})))
                        {bv(4096)})""", width=64, mutant=True)
    check("mutated non-power-of-two page mask", "n", "(bvuge n (_ bv1 64))",
          """(= (bvurem (bvand (bvadd n (_ bv6143 64)) (bvnot (_ bv6143 64)))
                    (_ bv6144 64)) (_ bv0 64))""", width=64, mutant=True)


def main():
    layout()
    diagnostic()
    clocks()
    system()


if __name__ == "__main__":
    main()
