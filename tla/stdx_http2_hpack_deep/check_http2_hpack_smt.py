#!/usr/bin/env python3
"""Arithmetic obligations for the sequential HTTP/2 and HPACK model.

Run SMT-LIB through Z3. Each theorem checks that its hypotheses are SAT
before asking for a counterexample. UNKNOWN and missing Z3 are failures.
"""
import ctypes
import shutil
import subprocess

TIMEOUT = 15000  # milliseconds per check-sat
MAX_WINDOW = 2**31 - 1
INT64_MAX = 2**63 - 1


def solve(script):
    if shutil.which("z3"):
        return subprocess.run(["z3", "-in", "-smt2"], input=script, text=True,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ModuleNotFoundError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)

    # Some hosts ship only libz3. Use the same SMT-LIB interface directly.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("requires Z3 (executable, Python bindings or libz3)")
    pointer, string = ctypes.c_void_p, ctypes.c_char_p
    for func, args, result in [
        (lib.Z3_mk_config, [], pointer),
        (lib.Z3_mk_context, [pointer], pointer),
        (lib.Z3_del_config, [pointer], None),
        (lib.Z3_del_context, [pointer], None),
        (lib.Z3_eval_smtlib2_string, [pointer, string], string),
    ]:
        func.argtypes, func.restype = args, result
    config = lib.Z3_mk_config()
    context = lib.Z3_mk_context(config)
    lib.Z3_del_config(config)
    try:
        return lib.Z3_eval_smtlib2_string(context, script.encode()).decode()
    finally:
        lib.Z3_del_context(context)


def obligations():
    # Each tuple is (name, free integer variables, hypotheses, conclusion).
    # The functions W, I and T are defined in the common prelude below.
    yield ("WINDOW_UPDATE: wire guard excludes zero and reserved bit", "inc",
           "(T inc)",
           "(= (not (or (= inc 0) (> inc M))) (<= 1 inc 2147483647))")
    update = "(W c) (W init) (<= (- init M) s M) (<= 1 inc M)"
    yield ("WINDOW_UPDATE: sums fit UInt32 / Int64 before rejection", "c s init inc",
           update, "(and (T (+ c inc)) (<= (- M) (+ s inc) IMax))")
    yield ("WINDOW_UPDATE: connection and stream guards", "c s init inc",
           update, """(and (= (<= (+ c inc) M) (<= inc (- M c)))
                           (= (<= (+ s inc) M) (<= inc (- M s)))
                           (=> (<= (+ c inc) M) (W (+ c inc)))
                           (=> (<= (+ s inc) M) (<= (- init M) (+ s inc) M)))""")
    yield ("DATA: two debits, no underflow, exact refund", "c s n",
           "(W c) (<= (- M) s M) (<= 1 n 16777215) (<= n c) (<= n s)",
           """(and (W (- c n)) (W (- s n)) (= (+ (- c n) n) c)
                   (= (+ (- s n) n) s) (= (- c s) (- (- c n) (- s n))))""")
    yield ("receive: debit, consume and batch connection credit", "c queued pending n used",
           """(W c) (W queued) (W pending) (= (+ c queued pending) 65535)
              (<= 0 n c) (<= 0 used (+ queued n))""",
           """(let ((credit (+ (- c n) pending used)) (left (- (+ queued n) used)))
                    (and (W credit) (W left) (= (+ credit left) 65535)))""")
    settings = "(W old) (W new) (<= (- old M) s M) (= delta (- new old))"
    yield ("SETTINGS: signed delta and inductive lower bound", "old new s delta",
           settings, """(and (<= (- M) delta M)
                             (<= (- new M) (+ s delta) IMax)
                             (=> (<= (+ s delta) M)
                                 (= (- (+ s delta) new) (- s old))))""")
    yield ("SETTINGS: ordered duplicate updates telescope", "old new s delta last",
           settings + " (W last) (<= (+ s delta) M) (<= (+ s delta (- last new)) M)",
           """(and (= (+ s delta (- last new)) (+ s (- last old)))
                   (<= (- last M) (+ s delta (- last new)) M))""")

    # Induction over the arbitrary-length FIFO in HeaderTable.reduceSizeTo.
    # total = removed + size. Model the live suffix as a sum of fields
    # >= 32. The tail bounds are the same invariant for the next iteration.
    loop = """(T total) (T target) (T removed) (= total (+ removed size))
              (>= count 0) (>= size (* 32 count)) (=> (= count 0) (= size 0))"""
    yield ("eviction: empty base and building a live suffix", "size count head",
           """(T size) (>= count 0) (>= size (* 32 count)) (=> (= count 0) (= size 0))
              (>= head 32) (T (+ size head))""",
           """(and (>= (+ size head) (* 32 (+ count 1)))
                   (=> (= size 0) (= count 0))
                   (=> (> size 0) (> count 0)))""")
    yield ("eviction: oldest removal preserves sum and decreases rank",
           "total target removed size count head tail",
           loop + """ (> size target) (>= head 32) (= size (+ head tail))
                       (>= tail (* 32 (- count 1))) (=> (= count 1) (= tail 0))""",
           """(let ((next (- size head)) (k (- count 1)) (gone (+ removed head)))
               (and (<= 0 next) (< next size) (<= 0 k) (< k count) (T gone)
                    (= (+ gone next) total) (>= next (* 32 k))
                    (=> (= k 0) (= next 0))))""")
    yield ("eviction: exit implies target, zero target empties",
           "total target removed size count",
           loop + " (not (and (> size target) (> count 0)))",
           "(and (<= 0 size target) (=> (= target 0) (= count 0)))")
    yield ("insert: resize to cap - field or clear oversized entry",
           "cap name value field target kept",
           """(T cap) (I name) (I value) (= field (+ name value 32)) (I field)
              (= target (ite (> field cap) 0 (- cap field))) (<= 0 kept target)""",
           """(let ((result (ite (> field cap) kept (+ kept field))))
               (and (>= field 32) (T target) (<= 0 result cap)
                    (=> (> field cap) (= result 0))
                    (=> (= field cap) (= result cap))))""")
    yield ("resize: retaining entries on increase is safe", "old cap used",
           "(T old) (T cap) (<= 0 used old) (<= old cap)", "(<= 0 used cap)")

    # Low n bits of a byte = byte mod 2^n. A saturated mask consumes
    # continuation bytes at shifts 0,7,...,56. At shift 63 the loop rejects
    # even a zero part. Use exact integers to exclude machine overflow.
    for n in (4, 5, 6, 7):
        mask = (1 << n) - 1
        yield (f"prefix {n}: mask and literal branch", "b low",
               f"(<= 0 b 255) (= low (mod b {mask + 1}))",
               f"""(and (<= 0 low {mask}) (I low)
                    (= b (+ (* (div b {mask + 1}) {mask + 1}) low))
                    (=> (< low {mask}) (<= low {mask - 1})))""")
    for shift in range(0, 63, 7):
        scale = 1 << shift
        yield (f"decodeIntAt: shift {shift} guard iff representable", "v b part",
               "(I v) (<= 0 b 255) (= part (mod b 128))",
               f"""(let ((sum (+ v (* part {scale})))
                         (guard (<= part (div (- IMax v) {scale}))))
                    (and (<= 0 part 127) (= guard (I sum))
                         (=> guard (and (I (* part {scale})) (>= sum v)))))""")
        # Encoder loop invariant: original = accumulator + remaining * scale.
        yield (f"writeInt/decodeIntAt: radix step {shift}", "orig acc remaining",
               f"(I orig) (<= 15 acc orig) (I remaining) (= orig (+ acc (* remaining {scale})))",
               f"""(let ((next (+ acc (* (mod remaining 128) {scale}))))
                    (and (I next) (= orig (+ next (* (div remaining 128) {scale * 128})))
                         (=> (< remaining 128) (= next orig))
                         (=> (= {shift} 56) (< remaining 128))))""")
    yield ("prefix: at most nine continuation bytes", "k shift",
           "(>= k 0) (= shift (* 7 k))",
           "(and (= (< shift 63) (< k 9)) (=> (< shift 63) (<= (+ 1 k) 9)))")
    yield ("prefix: cursor and string slice stay within block", "pos end len",
           "(I end) (<= 0 pos end) (< pos end) (<= 0 len (- end (+ pos 1)))",
           "(and (I (+ pos 1)) (<= (+ pos 1 len) end) (I (+ pos 1 len)))")
    yield ("Huffman: refill and output bound from minimum code length",
           "octets out bits width",
           """(>= octets 0) (>= out 0) (<= 1 bits 64) (<= 5 width 30)
              (<= (+ (* out 5) bits) (* octets 8))""",
           """(and (=> (> bits 56) (<= 0 (- bits width) 59))
                   (=> (<= bits 56) (<= (+ bits 8) 64))
                   (=> (<= width bits) (<= (+ out 1) (div (* octets 8) 5))))""")


def main():
    script = [f"""(set-option :timeout {TIMEOUT})
        (define-fun M () Int {MAX_WINDOW})
        (define-fun IMax () Int {INT64_MAX})
        (define-fun W ((x Int)) Bool (<= 0 x M))
        (define-fun I ((x Int)) Bool (<= 0 x IMax))
        (define-fun T ((x Int)) Bool (<= 0 x 4294967295))"""]
    expected = []
    proofs = list(obligations())
    for name, variables, hypotheses, conclusion in proofs:
        script.append("(push 1)")
        script.extend(f"(declare-const {var} Int)" for var in variables.split())
        script.append(f"""(assert (and {hypotheses})) (check-sat)
                          (assert (not {conclusion})) (check-sat) (pop 1)""")
        expected.extend([(name + " hypotheses", "sat"), (name, "unsat")])

    # Relate the machine addition in the two connection handlers to the
    # widened mathematical sum. The server adds before comparing to MAX_WINDOW.
    script.append("""(push 1)
        (declare-const conn (_ BitVec 32))
        (declare-const inc (_ BitVec 32))
        (assert (and (bvule conn #x7fffffff) (bvule inc #x7fffffff)
                     (bvugt inc #x00000000)))
        (check-sat)
        (assert (let ((wide (bvadd ((_ zero_extend 1) conn) ((_ zero_extend 1) inc)))
                      (u32 (bvadd conn inc)))
                  (or (distinct wide ((_ zero_extend 1) u32))
                      (distinct (bvugt u32 #x7fffffff)
                                (bvugt wide (_ bv2147483647 33))))))
        (check-sat) (pop 1)""")
    expected.extend([("UInt32 addition hypotheses", "sat"), ("UInt32 addition", "unsat")])

    controls = {
        "unchecked update": "(W a) (<= 1 b M) (> (+ a b) M)",
        "wrong nonnegative stream bound after shrink": "(W a) (W b) (< b a) (< (+ 0 (- b a)) 0)",
        "skip eviction": "(T a) (<= 32 b a) (> (+ a b) a)",
        "omit prefix guard": "(I a) (<= 0 b 127) (> (+ a (* b 72057594037927936)) IMax)",
    }
    for name, condition in controls.items():
        script.append(f"""(push 1) (declare-const a Int) (declare-const b Int)
                          (assert (and {condition})) (check-sat) (pop 1)""")
        expected.append((name, "sat"))

    results = solve("\n".join(script)).splitlines()
    if len(results) != len(expected):
        raise RuntimeError(f"unexpected Z3 output: {results[:10]}")
    for (name, want), got in zip(expected, results):
        if got != want:
            raise RuntimeError(f"{name}: expected {want}, got {got}")
    print(f"[PASS] Z3: {len(proofs) + 1} non-vacuous UNSAT proofs, "
          f"{len(controls)} SAT controls, timeout={TIMEOUT} ms")


if __name__ == "__main__":
    main()
