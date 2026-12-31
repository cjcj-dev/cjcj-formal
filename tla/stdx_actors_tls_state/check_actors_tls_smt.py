#!/usr/bin/env python3
"""SMT-LIB obligations. An unexpected SAT, UNSAT, unknown or error fails the run."""
import ctypes
import shutil
import subprocess

TIMEOUT = 15000


def solve(script):
    if shutil.which("z3"):
        return subprocess.run(["z3", "-in", "-smt2"], input=script, text=True,
                              stdout=subprocess.PIPE, check=True).stdout
    try:
        import z3
    except ImportError:
        pass
    else:
        context = z3.Context()
        return z3.Z3_eval_smtlib2_string(context.ref(), script)

    # Use the same parser and solver on Debian images with only the shared library.
    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("Install Z3 (CLI, z3-solver or libz3)")
    ptr = ctypes.c_void_p
    lib.Z3_mk_config.restype = ptr
    lib.Z3_mk_context.argtypes = [ptr]
    lib.Z3_mk_context.restype = ptr
    lib.Z3_del_config.argtypes = [ptr]
    lib.Z3_del_context.argtypes = [ptr]
    lib.Z3_eval_smtlib2_string.argtypes = [ptr, ctypes.c_char_p]
    lib.Z3_eval_smtlib2_string.restype = ctypes.c_char_p
    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


def check(topic, declarations, claims, controls):
    # Check the domain separately so inconsistent assumptions cannot prove a claim.
    cases = [("domain", "true", "sat")]
    cases.extend((name, f"(not {claim})", "unsat") for name, claim in claims.items())
    cases.extend((name, formula, "sat") for name, formula in controls.items())
    script = f"(set-option :timeout {TIMEOUT})\n" + declarations
    for _, query, _ in cases:
        script += f"\n(push) (assert {query}) (check-sat) (pop)\n"
    results = solve(script).split()
    if len(results) != len(cases):
        raise RuntimeError(f"{topic} invalid solver output {results}")
    for (name, _, expect), actual in zip(cases, results):
        if actual != expect:
            raise AssertionError(f"{topic} {name} expected {expect}, got {actual}")
    print(f"[PASS] Z3 {topic} | {len(claims)} UNSAT proofs, {len(controls)} SAT witnesses")


def actor_future():
    # Publication and the locked readiness test are serialized. A zero or
    # negative duration goes through the blocking get(), even after expiry.
    check("ActorFuture", """
(declare-const timeout Int)
(declare-const elapsed Int)
(declare-const publish Int)
(declare-const inspect Int)
(declare-const outcome Int)
(assert (and (>= elapsed 0) (>= inspect 0) (>= publish 0)
             (distinct publish inspect) (<= 1 outcome 3)))
(define-fun ready () Bool (< publish inspect))
(define-fun late () Bool (and (> timeout 0) (>= elapsed timeout)))
(define-fun result () Int (ite ready outcome 0))
; -1 means None, 0 continue waiting, 1..3 Okay/Exc/Err
(define-fun get () Int (ite ready result (ite late (- 1) 0)))
(define-fun remaining () Int (- timeout elapsed))
""", {
        "exclusive": "(not (and (= get (- 1)) ready))",
        "precedence": "(=> ready (= get outcome))",
        "timeout iff pending and expired": "(= (= get (- 1)) (and (not ready) late))",
        "blocking get": "(=> (<= timeout 0) (= get result))",
        "wait budget": "(=> (and (= get 0) (> timeout 0)) (and (< 0 remaining) (<= remaining timeout)))",
    }, {
        "expiry before readiness check": "(and ready late (distinct (ite late (- 1) result) get))",
        "later publication possible": "(and (= get (- 1)) (> publish inspect))",
    })


def alpn():
    # A finite list is empty or one frame followed by another list. Prove both
    # inverses for one arbitrary frame with an arbitrary, unchanged byte tail.
    # Strict descent gives induction over the whole inner vector.
    check("ALPN length octet", """
(declare-const n Int)
(declare-const b (_ BitVec 8))
(assert (<= 1 n 255))
""", {
        "prefix round trip": "(= (bv2int ((_ int2bv 8) n)) n)",
        "octet round trip": "(= ((_ int2bv 8) (bv2int b)) b)",
    }, {"overflow if guard removed": "(= ((_ int2bv 8) 256) #x00)"})

    # Lift the prefix to Int by the octet lemma. Read functions below only
    # have meaning on the half-open intervals specified by each length.
    check("ALPN byte vector", """
(declare-const n Int)
(declare-const tailLen Int)
(declare-const i Int)
(declare-fun payload (Int) Int)
(declare-fun tail (Int) Int)
(define-fun total () Int (+ 1 n tailLen))
(assert (and (<= 1 n 255) (>= tailLen 0) (<= total 65535) (>= i 0)))
(define-fun encode ((j Int)) Int
 (ite (= j 0) n (ite (<= j n) (payload (- j 1)) (tail (- j 1 n)))))
(define-fun consumed () Int (+ 1 (encode 0)))
(declare-fun wire (Int) Int)
(declare-const len Int)
(define-fun prefix () Int (wire 0))
(assert (and (<= 1 prefix 255) (< prefix len) (<= len 65535)))
(define-fun first ((j Int)) Int (wire (+ 1 j)))
(define-fun rest ((j Int)) Int (wire (+ 1 prefix j)))
(define-fun restLen () Int (- len (+ 1 prefix)))
(define-fun rebuild ((j Int)) Int
 (ite (= j 0) prefix (ite (<= j prefix) (first (- j 1)) (rest (- j 1 prefix)))))
""", {
        "decode lengths": "(and (= (encode 0) n) (= (- total consumed) tailLen))",
        "decode head": "(=> (< i n) (= (encode (+ 1 i)) (payload i)))",
        "decode tail": "(=> (< i tailLen) (= (encode (+ consumed i)) (tail i)))",
        "re-encode": "(=> (< i len) (= (rebuild i) (wire i)))",
        "descent": "(and (<= 0 restLen) (< restLen len) (= (+ 1 prefix restLen) len))",
    }, {
        "off by one": "(and (< i n) (distinct (encode i) (payload i)) (<= 0 (payload i) 255))",
        "boundary": "(and (= total 65535) (= n 255))",
    })


def hostname():
    # RFC 6125 sections 6.4.1 and 6.4.3, whole-label wildcard profile.
    # After ASCII folding, each distinct nonempty DNS label has a positive
    # token. 0 = empty, -1 = '*', -2 = embedded star. IPs take a separate path.
    check("DNS SAN", """
(declare-const c Int)
(assert (<= 0 c 127))
(define-fun lower ((b Int)) Int (ite (<= 65 b 90) (+ b 32) b))
(declare-const n Int)
(declare-const m Int)
(declare-const ip Bool)
(declare-fun host (Int) Int)
(declare-fun san (Int) Int)
(assert (and (>= n 0) (>= m 0)))
(define-fun literal ((i Int)) Bool
 (and (> (host i) 0) (= (host i) (san i))))
(define-fun suffix ((k Int)) Bool
 (forall ((i Int)) (=> (and (<= 1 i) (< i k)) (literal i))))
(define-fun wild () Bool (= (san 0) (- 1)))
(define-fun matches () Bool
 (and (not ip) (= n m) (> n 0) (suffix n)
      (ite wild (and (> n 1) (> (host 0) 0)) (literal 0))))
(declare-const j Int)
(assert (>= j 1))
""", {
        "ASCII fold": "(and (= (lower (lower c)) (lower c)) (=> (<= 65 c 90) (= (lower c) (lower (+ c 32)))))",
        "suffix scan induction": "(= (suffix (+ j 1)) (and (suffix j) (literal j)))",
        "exact acceptance": "(=> (and (not ip) (= m n) (> n 0) (literal 0) (suffix n)) matches)",
        "exact": "(=> (and matches (not wild)) (literal 0))",
        "one nonempty label": "(=> (and matches wild) (and (> (host 0) 0) (> n 1) (= n m)))",
        "wrong depth": "(=> (distinct n m) (not matches))",
        "suffix equality": "(=> (and matches (< j n)) (and (> (san j) 0) (= (san j) (host j))))",
        "no partial star or IP": "(=> (or ip (= (san 0) (- 2))) (not matches))",
        "wildcard acceptance": "(=> (and (not ip) (= m n) (> n 1) wild (> (host 0) 0) (suffix m)) matches)",
    }, {
        "accept example": "(and matches wild (= n 3))",
        "suffix-only drops extra label": """(and (not ip) (= m 3) (= n 4) wild
           (= (host 2) (san 1) 1) (= (host 3) (san 2) 2)
           (> (host 0) 0) (> (host 1) 0) (not matches))""",
    })


def digest(block, width):
    # RFC 6234 section 4, byte streams only. This is an arithmetic contract
    # for native Update/Final, independent of compression or hash values.
    check(f"digest B={block}", f"""
(define-fun B () Int {block})
(define-fun W () Int {width})
(declare-const before Int)
(declare-const chunk Int)
(declare-const z Int)
(define-fun n () Int (+ before chunk))
(assert (and (>= before 0) (>= chunk 0) (< (* 8 n) {1 << (8 * width)})))
(define-fun buffered () Int (+ (mod before B) chunk))
(define-fun full () Int (+ (div before B) (div buffered B)))
(define-fun r () Int (mod buffered B))
(define-fun blocks () Int (ite (< r (- B W)) 1 2))
(define-fun zeros () Int (- (* blocks B) r 1 W))
(define-fun padded () Int (+ n 1 zeros W))
""", {
        "stream conservation": "(and (= full (div n B)) (= r (mod n B)) (= n (+ (* full B) r)))",
        "alignment": "(and (= (mod padded B) 0) (= padded (* B (+ full blocks))))",
        "marker and length fit": "(and (<= 0 zeros) (< zeros B) (= (mod (+ n 1 zeros) B) (- B W)))",
        "minimal": "(=> (and (<= 0 z) (< z zeros)) (distinct (mod (+ n 1 z W) B) 0))",
    }, {
        "inclusive cutoff loses marker": "(and (= r (- B W)) (< (- B r 1 W) 0))",
        "discard partial buffer": "(distinct (mod chunk B) r)",
    })


def main():
    print(f"Z3 timeout={TIMEOUT} ms per query")
    actor_future()
    alpn()
    hostname()
    digest(64, 8)
    digest(128, 16)


if __name__ == "__main__":
    main()
