#!/usr/bin/env python3
"""Z3 proofs via SMT-LIB 2. No pip install needed with system libz3.

Each proof searches for a violation, with free constants universally quantified
by refutation. Machine arithmetic intrinsics are modeled by their contracts.
"""
import ctypes as C
import shutil
import subprocess

TIMEOUT = 15000


class Z3:
    def __init__(self):
        self.count = self.controls = 0
        self.lib = None
        for name in ('libz3.so.4', 'libz3.so', 'libz3.dylib', 'libz3.dll'):
            try:
                self.lib = C.CDLL(name)
                break
            except OSError:
                continue
        if self.lib:
            ptr, string = C.c_void_p, C.c_char_p
            for name, result, args in (
                    ('Z3_mk_config', ptr, []), ('Z3_del_config', None, [ptr]),
                    ('Z3_mk_context', ptr, [ptr]), ('Z3_del_context', None, [ptr]),
                    ('Z3_eval_smtlib2_string', string, [ptr, string])):
                fn = getattr(self.lib, name)
                fn.restype, fn.argtypes = result, args

    def solve(self, script):
        if self.lib:
            lib = self.lib
            config = lib.Z3_mk_config()
            ctx = lib.Z3_mk_context(config)
            lib.Z3_del_config(config)
            try:
                return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode().strip()
            finally:
                lib.Z3_del_context(ctx)
        if shutil.which('z3'):
            return subprocess.check_output(['z3','-in'], input=script, text=True, timeout=120).strip()
        import z3
        solver = z3.Solver()
        solver.set(timeout=TIMEOUT)
        solver.from_string(script.split('(check-sat)')[0])
        return str(solver.check())

    def prove(self, label, names, hypotheses, claim, defs='', mutant=False):
        decl = ''.join(f'(declare-const {n} Int)\n' for n in names.split())
        script = f"""(set-option :timeout {TIMEOUT})
{decl}{defs}
(assert {hypotheses})
(assert (not {claim}))
(check-sat)"""
        answer = self.solve(script)
        if answer != ('sat' if mutant else 'unsat'):
            raise RuntimeError(f'{label}: unexpected Z3 answer {answer}\n{script}')
        self.controls += int(mutant)
        self.count += int(not mutant)


def sort_proofs(prove):
    # All array ranges are inclusive in sort.cj except the PDQ scan's last.
    prove('IntroSort samples and PDQ ninther', 'b n',
          '(and (>= b 0) (> n 16) (<= (+ b n) 9223372036854775807))',
          """(and (< b mid e)
                  (=> (>= n 64) (< b (+ b off) mid (+ mid off) e))
                  (=> (>= n 128) (< (+ b 2) (- mid 1) mid (+ mid 1) (- e 2))))""",
          """(define-fun mid () Int (+ b (div n 2)))
             (define-fun off () Int (div n 4))
             (define-fun e () Int (- (+ b n) 1))""")
    # Compare/swap network, including duplicate values.
    prove('median network and multiset', 'a b c v', 'true',
          """(and (<= x y z) (<= (+ (cnt a) (cnt b) (cnt c)) 3)
          (= (+ (cnt a) (cnt b) (cnt c)) (+ (cnt x) (cnt y) (cnt z))))""",
          """(define-fun lo () Int (ite (< b a) b a))
          (define-fun hi () Int (ite (< b a) a b))
          (define-fun t () Int (ite (< c hi) c hi))
          (define-fun z () Int (ite (< c hi) hi c))
          (define-fun x () Int (ite (< t lo) t lo))
          (define-fun y () Int (ite (< t lo) lo t))
          (define-fun cnt ((w Int)) Int (ite (= w v) 1 0))""")
    prove('PDQ two-ended scans and pivot position', 'b e f l',
          '(and (<= 0 b) (< b f l) (<= l (+ e 1)))',
          """(and (<= b (- f 1) e) (<= b f e) (<= b (- l 1) e)
              (=> (< f (- l 1)) (<= (+ f 1) (- l 1)))
              (< (- (- l 1) (+ f 1)) (- l f)))""")
    # The boundary invariant is checked for an arbitrary position k. The
    # uninterpreted classifier abstracts < pivot or <= pivot as appropriate.
    prove('partition swap preserves classified prefix and suffix', 'b f l e k',
          """(and (<= 0 b) (< b f (- l 1)) (<= l (+ e 1)) (< b k) (<= k e)
           (not (left f)) (left (- l 1))
           (=> (< k f) (left k)) (=> (>= k l) (not (left k))))""",
          """(and (=> (< k (+ f 1)) (left after))
                  (=> (>= k (- l 1)) (not (left after))))""",
          """(declare-fun left (Int) Bool)
          (define-fun after () Int (ite (= k f) (- l 1) (ite (= k (- l 1)) f k)))""")
    prove('PDQ pivot placement and equal-prefix shortcut', 'b f e k p x prev',
          """(and (<= 0 b) (< b f) (<= f (+ e 1)) (<= b k e)
                  (<= prev x p) (not (< prev p)))""",
          '(and (= x p) (<= b (- f 1) e) (< (- e (- f 1)) (+ 1 (- e b))))')
    prove('branchless block offsets and 4-bit packing', 'f l i j k',
          '(and (>= f 0) (>= (- l f) 32) (<= 0 i 15) (<= 0 j 15) (<= 0 k i))',
          '(and (<= f (+ f i)) (< (+ f i) (- l 1 j) l) (<= (+ (* 4 k) 3) 63))')
    prove('IntroSort crossed cursors, last test and swap', 'b e i j',
          '(and (<= 0 b) (< b e) (<= b i) (<= (- b 1) j (- e 1)) (<= j i (+ j 1)))',
          '(and (<= b i e) (=> (< i e) (<= (+ i 1) e)))')
    # This branch changes a performance heuristic. Both recursion choices
    # are safe. Verify the actual discrepancy separately from index safety.
    prove('duplicate count threshold witness', 'n c',
          '(and (= n 3037000503) (= c (- n 3)))',
          """(and (< (- n 1) (* c c))
            (bvsge ((_ int2bv 64) (- n 1))
                   (bvmul ((_ int2bv 64) c) ((_ int2bv 64) c))))""")
    prove('pivot gap and strict recursion progress', 'b e lo hi',
          '(and (<= 0 b e) (<= (- b 1) lo) (<= (+ lo 2) hi (+ e 1)))',
          '(and (<= 0 (+ (- lo b) 1) (- e b)) (<= 0 (+ (- e hi) 1) (- e b)))')
    prove('heap relative child and leaf guard', 'b n i',
          '(and (<= 0 b) (<= 0 i) (< i n) (<= (+ b (* 2 n)) 9223372036854775807))',
          """(and (< i child) (<= (+ b child 1) 9223372036854775807)
           (= (< child n) (< i (div n 2)))
           (=> (< child n) (<= b (+ b child) (- (+ b n) 1))))""",
          '(define-fun child () Int (+ (* i 2) 1))')
    # A swap is an involution on positions, including coincident indices.
    prove('swap permutation and frame', 'i j k n',
          '(and (<= 0 i) (< i n) (<= 0 j) (< j n) (<= 0 k) (< k n))',
          """(and (= (sw (sw k)) k) (<= 0 (sw k)) (< (sw k) n)
             (=> (distinct k i j) (= (sw k) k)))""",
          '(define-fun sw ((x Int)) Int (ite (= x i) j (ite (= x j) i x)))')
    # Forward: i,j consumed. Backward: i,j remaining. With both runs
    # nonempty the output cannot overwrite unread unbuffered data.
    prove('both merge directions, gallop and scratch capacity', 'b m n i j g h',
          """(and (<= 0 b) (<= 0 i) (< i m) (<= 0 j) (< j n)
              (<= 0 g (- m i)) (<= 0 h (- n j)) (<= (+ b m n) 9223372036854775807))""",
          """(and (<= b (+ b i j)) (< (+ b i j) (+ b m j) (+ b m n))
             (< (+ b i j g) (+ b m n)) (< (+ b i j h) (+ b m n))
             (<= (* 2 (ite (<= m n) m n)) (+ m n))
             (=> (and (> i 0) (> j 0)) (< (- (+ b i) 1) (- (+ b i j) 1) (+ b m n))))""")
    prove('bottom-up merge cut and tail', 'l w n',
          '(and (<= 0 l) (< l n) (<= 1 w) (< w n) (<= (+ l (* 2 w)) 9223372036854775807))',
          '(and (< l mid) (<= mid r n) (=> (< mid r) (and (<= l (- mid 1)) (< mid n))))',
          """(define-fun mid () Int (ite (< (+ l w) n) (+ l w) n))
             (define-fun r () Int (ite (< (+ l w w) n) (+ l w w) n))""")
    prove('stable merge heads and tails', 'a b i j', '(< i j)',
          """(and (= (ite (> a b) j i) (ite (before a i b j) i j))
                  (= (ite (> a b) i j) (ite (before a i b j) j i))
                  (= (ite (>= a b) i j) (ite (before (- a) i (- b) j) i j)))""",
          """(define-fun before ((x Int)(p Int)(y Int)(q Int)) Bool
             (or (< x y) (and (= x y) (< p q))))""")
    # For an arbitrary tag t, consumed-prefix multiplicity rises by precisely
    # the tag just emitted. Induct from empty prefixes to both exhausted runs.
    prove('merge permutation step', 'm n i j t',
          '(and (<= 0 i) (< i m) (<= 0 j) (< j n))',
          """(and (= (count (+ i 1) j) (+ (count i j) (ite (= t i) 1 0)))
                  (= (count i (+ j 1)) (+ (count i j) (ite (= t (+ m j)) 1 0)))
                  (= (count 0 0) 0)
                  (= (count m n) (ite (and (<= 0 t) (< t (+ m n))) 1 0)))""",
          """(define-fun count ((x Int)(y Int)) Int
             (+ (ite (and (<= 0 t) (< t x)) 1 0) (ite (and (<= m t) (< t (+ m y))) 1 0)))""")
    prove('binary search progress', 'l r', '(and (<= 0 l) (< l r))',
          '(and (<= l mid) (< mid r) (< (- mid l) (- r l)) (< (- r mid 1) (- r l)))',
          '(define-fun mid () Int (+ l (div (- r l) 2)))')
    prove('run-stack adjacent merge and retained right boundary', 'b x y z n',
          '(and (<= 0 b) (> x 0) (> y 0) (> z 0) (<= (+ b x y z) n 9223372036854775807))',
          """(and (< b (+ b x) (+ b (+ x y)) (+ b x y z))
              (= (+ b (+ x y) z) (+ b x (+ y z)))
              (<= (+ x y) n) (<= (+ y z) n))""")
    prove('mutant right wins ties', 'a b', 'true', '(= (< a b) (<= a b))', mutant=True)


def endian(prove, w):
    n = w // 8
    bv = f'(_ BitVec {w})'
    decl = f'(declare-const x {bv})\n'
    decl += ''.join(f'(declare-const b{i} (_ BitVec 8))\n' for i in range(n))
    def write(x, little):
        return [f'((_ extract 7 0) (bvlshr {x} (_ bv{8*(i if little else n-1-i)} {w})))'
                for i in range(n)]
    def read(bs, little):
        value = f'(_ bv0 {w})'
        for i, b in enumerate(bs):
            k = 8*(i if little else n-1-i)
            value = f'(bvor {value} (bvshl ((_ zero_extend {w-8}) {b}) (_ bv{k} {w})))'
        return value
    bs = [f'b{i}' for i in range(n)]
    for little in (True, False):
        out = write('x', little)
        inv = write(read(bs, little), little)
        eqs = [f'(= {read(out, little)} x)']
        eqs += [f'(= {b} {a})' for a, b in zip(bs, inv)]
        eqs += [f'(= {b} ((_ extract {i*8+7} {i*8}) x))'
                for i, b in enumerate(out if little else reversed(out))]
        prove(f'I/U{w} endian {little} both inverses and byte order', '', 'true',
              '(and '+' '.join(eqs)+')', decl)
    if w == 16:
        prove('mutant mixed byte order', '', 'true', f'(= x {read(write("x", True), False)})', decl, True)


def arithmetic(prove, w, signed):
    mod = 1 << w
    low = -(mod//2) if signed else 0
    high = low+mod-1
    lo = f'(- {-low})' if signed else '0'
    tag = ('Int' if signed else 'UInt')+str(w)
    # Independent of the operation: exact z may be any mathematical integer.
    # Split into machine bits and high word. Checked succeeds iff the high
    # word is the sign extension (zero extension for unsigned).
    defs = f"""
    (define-fun bits () Int (mod z {mod}))
    (define-fun neg () Bool (> bits {high}))
    (define-fun wrap () Int (ite neg (- bits {mod}) bits))
    (define-fun highword () Int (div z {mod}))
    (define-fun ok () Bool (= highword (ite neg (- 1) 0)))
    (define-fun sat () Int (ite ok wrap (ite (< z 0) {lo} {high})))"""
    prove(tag+' checked, saturating and wrapping exactness', 'z', 'true',
          f"""(and (= ok (<= {lo} z {high})) (=> ok (= wrap z))
              (= wrap (+ {lo} (mod (- z {lo}) {mod}))) (<= {lo} wrap {high})
              (= sat (ite (< z {lo}) {lo} (ite (> z {high}) {high} z))))""", defs)
    domain = f'(and (<= {lo} a {high}) (<= {lo} b {high}))'
    prove(tag+' add/sub/inc/dec/neg overflow tests', 'a b', domain,
          f"""(and (= (fits (+ a b)) (<= (- {lo} b) a (- {high} b)))
            (= (fits (- a b)) (<= (+ {lo} b) a (+ {high} b)))
            (= (fits (+ a 1)) (< a {high})) (= (fits (- a 1)) (> a {lo}))
            (= (fits (- a)) {'(distinct a '+lo+')' if signed else '(= a 0)'}))""",
          f'(define-fun fits ((v Int)) Bool (<= {lo} v {high}))')
    prove(tag+' exact widened product and magnitude guard', 'a b', domain,
          f"""(and (<= {f'(- {mod*mod//2})' if signed else '0'} (* a b) {mod*mod//(2 if signed else 1)-1})
          (= (<= {lo} (* a b) {high})
             (<= (* (abs a) (abs b)) (ite (xor (< a 0) (< b 0)) (- {lo}) {high}))))""")
    # Truncation toward zero: Euclidean quotient of magnitudes, then signs.
    prove(tag+' division and remainder', 'a b', f'(and {domain} (distinct b 0))',
          f"""(and (= a (+ (* b q) r)) (< (abs r) (abs b))
             (or (= r 0) (= (< r 0) (< a 0))) (<= {lo} r {high})
             (= (not (<= {lo} q {high})) (and (= a {lo}) (= b (- 1)))))""",
          """(define-fun mag () Int (div (abs a) (abs b)))
             (define-fun q () Int (ite (xor (< a 0) (< b 0)) (- mag) mag))
             (define-fun r () Int (ite (< a 0) (- (mod (abs a) (abs b))) (mod (abs a) (abs b))))""")
    # The checkedMod examples reject Min % -1 on quotient overflow even
    # though its remainder is zero. Guard division before consulting SMT div
    # (which is total, including at zero). Saturating/wrapping mod use r.
    prove(tag+' checked div/mod domain', 'a b', domain,
          f"""(and (=> (= b 0) (not valid))
                (= valid (and (distinct b 0) (<= {lo} q {high})))
                (=> (and (distinct b 0) (not valid)) (= (- a (* b q)) 0)))""",
          f"""(define-fun valid () Bool (and (distinct b 0) (not (and (= a {lo}) (= b (- 1))))))
              (define-fun mag () Int (div (abs a) (abs b)))
              (define-fun q () Int (ite (xor (< a 0) (< b 0)) (- mag) mag))""")
    if signed:
        prove(tag+'.Min / -1 and negation', 'z', f'(= z (- {lo}))',
              f'(and (not ok) (= wrap {lo}) (= sat {high}) (= z (div {lo} (- 1))) (= (mod {lo} (- 1)) 0))', defs)
    else:
        prove(tag+' unsigned negation', 'z a', f'(and (<= 0 a {high}) (= z (- a)))',
              f'(and (= ok (= a 0)) (= sat 0) (= wrap (ite (= a 0) 0 (- {mod} a))))', defs)
    # Tie bit-vector results to widened operations. A w+1 bit sum or
    # difference represents the mathematical result (unsigned borrow uses
    # the top bit). For multiplication use 2w bits and the range lemma above.
    ext = 'sign_extend' if signed else 'zero_extend'
    bvdecl = f'(declare-const x (_ BitVec {w}))(declare-const y (_ BitVec {w}))'
    claims = []
    for op, extra in [('bvadd',1), ('bvsub',1), ('bvmul',w)]:
        wide = f'({op} ((_ {ext} {extra}) x) ((_ {ext} {extra}) y))'
        result = f'({op} x y)'
        claims.append(f'(= {result} ((_ extract {w-1} 0) {wide}))')
        if op != 'bvmul':
            if signed:
                rel = '=' if op == 'bvadd' else 'distinct'
                test = f'(and ({rel} (sign x) (sign y)) (distinct (sign x) (sign {result})))'
            else:
                test = f'(bvult {result} x)' if op == 'bvadd' else '(bvult x y)'
            claims.append(f'(= {test} (distinct {wide} ((_ {ext} 1) {result})))')
    prove(tag+' widened low bits and carry/sign flags', '', 'true',
          '(and '+' '.join(claims)+')',
          bvdecl+f'(define-fun sign ((a (_ BitVec {w}))) (_ BitVec 1) ((_ extract {w-1} {w-1}) a))')
    if signed and w == 64:
        prove('mutant abs(Int64.Min) fits', 'z', f'(= z (abs {lo}))', 'ok', defs, True)
    prove(tag+' shift count policies', '', 'true',
          f"""(and (= (ite (bvuge y (_ bv{w} 64)) (bvand y (_ bv{w-1} 64)) y)
                       (bvurem y (_ bv{w} 64)))
              (= (bvult y (_ bv{w} 64)) (= y (bvand y (_ bv{w-1} 64))))
              (bvult (ite (bvuge y (_ bv{w} 64)) (_ bv{w-1} 64) y) (_ bv{w} 64)))""",
          '(declare-const y (_ BitVec 64))')


def uniformity(prove):
    # Euclidean witnesses M=q*u+r; M is the largest nonnegative draw.
    # r+1 <= u, so the second remainder is just a conditional reset.
    prove('threshold inclusive cardinality and no overflow', 'M u q r',
          '(and (<= 1 u M) (>= q 1) (<= 0 r) (< r u) (= M (+ (* q u) r)))',
          """(and (<= 1 (+ r 1) u M) (<= 0 t M) (= (+ t 1) (* blocks u)) (>= blocks 1))""",
          """(define-fun t () Int (- M (ite (= (+ r 1) u) 0 (+ r 1))))
             (define-fun blocks () Int (ite (= (+ r 1) u) (+ q 1) q))""")
    prove('threshold formula uses true modulo', 'M u', '(<= 1 u M)',
          """(and (>= (div M u) 1) (= M (+ (* (div M u) u) r)) (<= 0 r) (< r u)
             (= (mod (+ r 1) u) (ite (= (+ r 1) u) 0 (+ r 1))))""",
          '(define-fun r () Int (mod M u))')
    # Bijection between accepted draws and [0,blocks) x [0,u).
    prove('bucket preimages exactly blocks per residue', 'u blocks k v',
          '(and (> u 0) (> blocks 0) (<= 0 v) (< v u))',
          """(and (= (and (<= 0 x) (< x (* blocks u))) (and (<= 0 k) (< k blocks)))
             (= (div x u) k) (= (mod x u) v))""",
          '(define-fun x () Int (+ (* k u) v))')
    prove('accepted draw has a bucket', 'u blocks x',
          '(and (> u 0) (> blocks 0) (<= 0 x) (< x (* blocks u)))',
          """(and (= x (+ (* (div x u) u) (mod x u))) (<= 0 (mod x u)) (< (mod x u) u)
             (<= 0 (div x u)) (< (div x u) blocks))""")
    prove('mutant no rejection', 'u M', '(and (= u 3) (= M 255))', '(= (mod (+ M 1) u) 0)', mutant=True)


def main():
    z = Z3()
    sort_proofs(z.prove)
    print('[OK] SMT partition, pivot, heap, search, merge bounds, stability and permutation', flush=True)
    for w in (8, 16, 32, 64):
        endian(z.prove, w)
        for signed in (True, False):
            arithmetic(z.prove, w, signed)
        print(f'[OK] SMT {w}-bit endian bijections and signed/unsigned arithmetic contracts', flush=True)
    uniformity(z.prove)
    print(f'[OK] SMT uniform rejection under uniform independent draws, {z.count} UNSAT proofs, {z.controls} SAT controls')


if __name__ == '__main__':
    main()
