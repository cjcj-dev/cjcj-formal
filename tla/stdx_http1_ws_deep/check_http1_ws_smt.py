#!/usr/bin/env python3
"""Z3 SMT formal verification suite for cangjie-stdx HTTP/1.1 & WebSocket.

Proves arithmetic, bit-vector, and slice-bounds invariants directly mirroring:
  - BufferedReader single-slab parser (tryRequestHead, scanRequestLine,
    scanField, readOwnedFields, FieldSpan UInt16 offsets, pipelined cursor)
  - ResponseBuffer & BufferedWriter.sendResponse writev iovec bounds
  - Int64.fromHexStr chunk-size hex accumulation & HttpChunkedBodyProvider
    total-length overflow witness + guarded fix proof
  - Header-size / header-count enforcement equivalence & wire memory bound
  - WebSocket RFC 6455 7/16/64-bit minimal length partition, MSB=0 Int64 safety,
    control/close frame limits, close status code partition, masking XOR
    involution, big-endian roundtrips, and RFC 3629 Utf8Validator ranges.

Each theorem first verifies hypotheses are SAT (non-vacuous) before proving
the negated conclusion is UNSAT. Negative controls verify that dropping key
guards yields SAT counterexamples (including real bug http_body.cj:363).
"""
import ctypes
import shutil
import subprocess
import time

TIMEOUT = 15000  # milliseconds per check-sat
READ_CHUNK_SIZE = 4096
WRITE_CHUNK_SIZE = 4096
BODY_WINDOW = 16384
MAX_LINE_SIZE = 32 * 1024
DEFAULT_MAX_HEADER_COUNT = 100
INT64_MAX = (1 << 63) - 1
UINT16_MAX = 65535
MAX_FRAME_PAYLOAD_LENGTH = 20 * 1024 * 1024


def solve_smt2(script: str) -> str:
    if shutil.which("z3"):
        return subprocess.run(
            ["z3", "-in", "-smt2"],
            input=script,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
        ).stdout
    try:
        import z3  # type: ignore
    except ModuleNotFoundError:
        pass
    else:
        ctx = z3.Context()
        return z3.Z3_eval_smtlib2_string(ctx.ref(), script)

    for name in ("libz3.so.4", "libz3.so", "libz3.dylib", "libz3.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        raise RuntimeError("requires Z3 (executable, Python bindings, or libz3)")

    ptr_t, str_t = ctypes.c_void_p, ctypes.c_char_p
    for func, args, res in [
        (lib.Z3_mk_config, [], ptr_t),
        (lib.Z3_mk_context, [ptr_t], ptr_t),
        (lib.Z3_del_config, [ptr_t], None),
        (lib.Z3_del_context, [ptr_t], None),
        (lib.Z3_eval_smtlib2_string, [ptr_t, str_t], str_t),
    ]:
        func.argtypes, func.restype = args, res

    cfg = lib.Z3_mk_config()
    ctx = lib.Z3_mk_context(cfg)
    lib.Z3_del_config(cfg)
    try:
        return lib.Z3_eval_smtlib2_string(ctx, script.encode()).decode()
    finally:
        lib.Z3_del_context(ctx)


def parse_results(output: str):
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    for ln in lines:
        if ln.startswith("(error"):
            raise RuntimeError(f"Z3 error: {ln}")
    return lines


def integer_obligations():
    """QF_LIA / QF_NIA theorems over unbounded integers."""
    # 1. Single-slab request-line and FieldSpan UInt16 & slice bounds
    yield (
        "Single-slab tryRequestHead: request-line & FieldSpan UInt16 slice bounds",
        "curRead curWrite start first second pos colon beg last end finalPos",
        """
        (<= 0 curRead curWrite 4096)
        (or (= start curRead) (and (<= (+ curRead 2) curWrite) (= start (+ curRead 2))))
        (< start first)
        (<= (- first start) 100)
        (< (+ first 1) second)
        (<= (+ second 11) curWrite)
        (<= (+ second 11) pos)
        (< pos colon)
        (< colon beg)
        (<= beg last)
        (<= last end)
        (<= (+ end 2) finalPos)
        (<= finalPos curWrite)
        """,
        """
        (let ((textLen (- finalPos start))
              (relFirst (- first start))
              (relSecond (- second start))
              (relPos (- pos start))
              (relColon (- colon start))
              (relBeg (- beg start))
              (relLast (- last start))
              (relEnd (- end start)))
          (and
            (<= 0 relFirst relSecond)
            (<= (+ relSecond 11) relPos)
            (< relPos relColon)
            (< relColon relBeg)
            (<= relBeg relLast relEnd)
            (<= (+ relEnd 2) textLen)
            (<= 0 relColon 65535)
            (<= 0 relBeg 65535)
            (<= 0 relLast 65535)
            (<= 0 relEnd 65535)
            (<= 0 (- curWrite finalPos) 4096)))
        """,
    )

    # 2. Pipelined cursor conservation across request-head consumption
    yield (
        "Single-slab pipelining: curRead advance conserves unread bytes",
        "curRead curWrite start finalPos nextBytes",
        """
        (<= 0 curRead start finalPos curWrite 4096)
        (= nextBytes (- curWrite finalPos))
        """,
        """
        (and (<= 0 nextBytes 4096)
             (= (+ (- finalPos curRead) nextBytes) (- curWrite curRead)))
        """,
    )

    # 3. ResponseBuffer / BufferedWriter.sendResponse writev iovec bounds
    yield (
        "ResponseBuffer + sendResponse: inline / grow / writev iovec safety",
        "headSize len bodySize joinedSize",
        """
        (<= 4096 headSize 1048576)
        (<= 0 len headSize)
        (<= 0 bodySize 1048576)
        (= joinedSize (ite (>= (* headSize 2) (+ len bodySize)) (* headSize 2) (+ len bodySize)))
        """,
        """
        (and
          (=> (<= bodySize (- headSize len))
              (and (<= 0 (+ len bodySize) headSize)))
          (=> (and (> bodySize (- headSize len)) (<= bodySize 4096))
              (and (<= 0 (+ len bodySize) joinedSize) (> joinedSize 4096)))
          (=> (> bodySize 4096)
              (and (<= 0 len headSize) (<= 0 bodySize))))
        """,
    )

    # 4. HttpNormalBodyProvider remaining-length arithmetic (no underflow/overflow)
    yield (
        "HttpNormalBodyProvider: remaining length and readLen bounds",
        "contentLen readLen bufSize n",
        f"""
        (<= 0 contentLen {INT64_MAX})
        (<= 0 readLen contentLen)
        (< readLen contentLen)
        (<= 1 bufSize 65536)
        (<= 1 n)
        (<= n bufSize)
        (<= n (- contentLen readLen))
        """,
        """
        (and (<= 0 (- contentLen readLen))
             (<= (+ readLen n) contentLen)
             (= (- contentLen (+ readLen n)) (- (- contentLen readLen) n)))
        """,
    )

    # 5. Guarded chunked total-length accumulation prevents Int64 overflow
    yield (
        "HttpChunkedBodyProvider: guarded accumulation prevents Int64 overflow",
        "contentLen chunkSize maxBody",
        f"""
        (<= 0 contentLen {INT64_MAX})
        (<= 0 chunkSize {INT64_MAX})
        (<= 0 maxBody {INT64_MAX})
        (=> (> maxBody 0) (<= contentLen maxBody))
        (<= chunkSize (- {INT64_MAX} contentLen))
        (=> (> maxBody 0) (<= chunkSize (- maxBody contentLen)))
        """,
        f"""
        (and (<= 0 (+ contentLen chunkSize) {INT64_MAX})
             (=> (> maxBody 0) (<= (+ contentLen chunkSize) maxBody)))
        """,
    )

    # 6. Header-limit equivalence between tryRequestHead and readHeaderFields
    yield (
        "Header limits: fast-path tryRequestHead and fallback readHeaderFields agree",
        "total nameLen valLen count maxHdrSize",
        """
        (<= 0 total 1000000)
        (<= 1 nameLen 32768)
        (<= 0 valLen 32768)
        (<= 0 count 100)
        (<= 0 maxHdrSize 1000000)
        """,
        """
        (let ((nextTotal (+ total nameLen valLen 1))
              (nextCount (+ count 1)))
          (= (or (= count 100) (and (not (= maxHdrSize 0)) (>= nextTotal maxHdrSize)))
             (or (> nextCount 100) (and (not (= maxHdrSize 0)) (>= nextTotal maxHdrSize)))))
        """,
    )

    # 7. Total request-head wire memory upper bound with MAX_LINE_SIZE & DEFAULT_MAX_HEADER_COUNT
    yield (
        "Header wire memory bound: <= (DEFAULT_MAX_HEADER_COUNT + 1) * MAX_LINE_SIZE",
        "reqLineLen headerCount avgHdrLen wireBytes",
        """
        (<= 0 reqLineLen 32768)
        (<= 0 headerCount 100)
        (<= 0 avgHdrLen 32768)
        (= wireBytes (+ reqLineLen (* headerCount avgHdrLen)))
        """,
        "(<= wireBytes 3309568)",
    )

    # 8. WebSocket 7/16/64-bit minimal length partition & header size bounds
    yield (
        "WebSocket RFC 6455: 7/16/64-bit minimal length encoding is a total partition",
        "n",
        f"(<= 0 n {INT64_MAX})",
        f"""
        (let ((is7  (and (<= 0 n) (<= n 125)))
              (is16 (and (<= 126 n) (<= n 65535)))
              (is64 (and (<= 65536 n) (<= n {INT64_MAX}))))
          (and (or is7 is16 is64)
               (not (and is7 is16))
               (not (and is7 is64))
               (not (and is16 is64))))
        """,
    )

    # 9. WebSocket control & Close frame payload bounds
    yield (
        "WebSocket RFC 6455: control frame <=125 forces 7-bit wire len; Close 2+reason <=125",
        "reasonLen payloadLen",
        """
        (<= 0 reasonLen 123)
        (= payloadLen (+ 2 reasonLen))
        """,
        "(and (<= 2 payloadLen 125) (not (= payloadLen 1)))",
    )

    # 10. WebSocket close status code validity partition (RFC 6455 §7.4 + IANA)
    yield (
        "WebSocket RFC 6455: isValidCloseStatusCode excludes all reserved/wire-forbidden codes",
        "s",
        "(<= 0 s 65535)",
        """
        (let ((valid (not (or (< s 1000) (>= s 5000) (= s 1004) (= s 1005)
                              (= s 1006) (= s 1015) (and (>= s 1016) (<= s 2999))))))
          (and
            (=> valid (or (and (<= 1000 s) (<= s 1003))
                          (and (<= 1007 s) (<= s 1014))
                          (and (<= 3000 s) (<= s 4999))))
            (=> (or (= s 1004) (= s 1005) (= s 1006) (= s 1015)) (not valid))))
        """,
    )


def bitvector_obligations():
    """QF_BV theorems for exact bit-level hex parsing, 64-bit length, masking XOR, UTF-8."""
    # 11. Int64.fromHexStr: 16-digit hex accumulation with d0 <= 7 never overflows signed Int64
    decls_16 = "\n".join(f"(declare-const d{i} (_ BitVec 64))" for i in range(16))
    bounds_16 = ["(bvule d0 #x0000000000000007)"] + [
        f"(bvule d{i} #x000000000000000f)" for i in range(1, 16)
    ]
    acc = "d0"
    for i in range(1, 16):
        acc = f"(bvor (bvshl {acc} #x0000000000000004) d{i})"
    yield (
        "Int64.fromHexStr (16 hex digits, d0<=7): non-negative signed Int64 & exact bit concat",
        decls_16,
        "\n".join(bounds_16),
        f"""
        (let ((acc {acc})
              (cat (concat ((_ extract 3 0) d0) ((_ extract 3 0) d1)
                           ((_ extract 3 0) d2) ((_ extract 3 0) d3)
                           ((_ extract 3 0) d4) ((_ extract 3 0) d5)
                           ((_ extract 3 0) d6) ((_ extract 3 0) d7)
                           ((_ extract 3 0) d8) ((_ extract 3 0) d9)
                           ((_ extract 3 0) d10) ((_ extract 3 0) d11)
                           ((_ extract 3 0) d12) ((_ extract 3 0) d13)
                           ((_ extract 3 0) d14) ((_ extract 3 0) d15))))
          (and (= acc cat)
               (bvsge acc #x0000000000000000)
               (= ((_ extract 63 63) acc) #b0)))
        """,
    )

    # 12. WebSocket 64-bit payload length MSB=0 iff non-negative Int64 & roundtrip with fromInt64
    decls_8 = "\n".join(f"(declare-const b{i} (_ BitVec 8))" for i in range(8))
    to_i64 = "((_ zero_extend 56) b0)"
    for i in range(1, 8):
        to_i64 = f"(bvor (bvshl {to_i64} #x0000000000000008) ((_ zero_extend 56) b{i}))"
    roundtrip_eqs = "\n".join(
        f"(= ((_ extract 7 0) (bvlshr val (_ bv{(7 - i) * 8} 64))) b{i})"
        for i in range(8)
    )
    yield (
        "WebSocket 64-bit length: (b0 & 0x80) == 0 <=> non-negative Int64 & fromInt64 roundtrip",
        decls_8,
        "(= (bvand b0 #x80) #x00)",
        f"""
        (let ((val {to_i64}))
          (and (bvsge val #x0000000000000000)
               (= ((_ extract 63 63) val) #b0)
               (and {roundtrip_eqs})))
        """,
    )

    # 13. WebSocket 16-bit status code roundtrip: toUInt16(fromUInt16(s)) == s
    yield (
        "WebSocket Close status: toUInt16(fromUInt16(s)) == s for all 16-bit codes",
        "(declare-const s (_ BitVec 16))",
        "true",
        """
        (let ((hi ((_ extract 15 8) s))
              (lo ((_ extract 7 0) s)))
          (= (bvor (bvshl ((_ zero_extend 8) hi) #x0008) ((_ zero_extend 8) lo)) s))
        """,
    )

    # 14. WebSocket RFC 6455 §5.3 masking XOR involution for all 4 key lanes
    yield (
        "WebSocket RFC 6455 §5.3: maskOrUnmask(k, maskOrUnmask(k, x)) == x (all 4 key lanes)",
        """
        (declare-const k0 (_ BitVec 8))
        (declare-const k1 (_ BitVec 8))
        (declare-const k2 (_ BitVec 8))
        (declare-const k3 (_ BitVec 8))
        (declare-const x0 (_ BitVec 8))
        (declare-const x1 (_ BitVec 8))
        (declare-const x2 (_ BitVec 8))
        (declare-const x3 (_ BitVec 8))
        """,
        "true",
        """
        (and (= (bvxor (bvxor x0 k0) k0) x0)
             (= (bvxor (bvxor x1 k1) k1) x1)
             (= (bvxor (bvxor x2 k2) k2) x2)
             (= (bvxor (bvxor x3 k3) k3) x3))
        """,
    )

    # 15. RFC 3629 Utf8Validator: rejects overlong (C0-C1, E0 80-9F, F0 80-8F), surrogates (ED A0-BF), >U+10FFFF (F4 90-BF, F5-FF)
    yield (
        "Utf8Validator (RFC 3629): exact rejection of overlongs, surrogates, and >U+10FFFF",
        """
        (declare-const b0 (_ BitVec 8))
        (declare-const b1 (_ BitVec 8))
        """,
        "true",
        """
        (let ((accept1 (bvule b0 #x7f))
              (accept2 (and (bvuge b0 #xc2) (bvule b0 #xdf) (bvuge b1 #x80) (bvule b1 #xbf)))
              (accept3 (or (and (= b0 #xe0) (bvuge b1 #xa0) (bvule b1 #xbf))
                           (and (or (and (bvuge b0 #xe1) (bvule b0 #xec)) (= b0 #xee) (= b0 #xef))
                                (bvuge b1 #x80) (bvule b1 #xbf))
                           (and (= b0 #xed) (bvuge b1 #x80) (bvule b1 #x9f))))
              (accept4 (or (and (= b0 #xf0) (bvuge b1 #x90) (bvule b1 #xbf))
                           (and (bvuge b0 #xf1) (bvule b0 #xf3) (bvuge b1 #x80) (bvule b1 #xbf))
                           (and (= b0 #xf4) (bvuge b1 #x80) (bvule b1 #x8f)))))
          (and
            (=> (or (= b0 #xc0) (= b0 #xc1) (bvuge b0 #xf5))
                (not (or accept1 accept2 accept3 accept4)))
            (=> (and (= b0 #xe0) (bvuge b1 #x80) (bvule b1 #x9f)) (not accept3))
            (=> (and (= b0 #xed) (bvuge b1 #xa0) (bvule b1 #xbf)) (not accept3))
            (=> (and (= b0 #xf0) (bvuge b1 #x80) (bvule b1 #x8f)) (not accept4))
            (=> (and (= b0 #xf4) (bvuge b1 #x90) (bvule b1 #xbf)) (not accept4))))
        """,
    )


def negative_controls():
    """SAT counterexample witnesses proving guards are necessary & real bugs exist."""
    # NC-1: Real bug [FIND] http_body.cj:363 — unguarded contentLength += chunkSize overflows Int64!
    yield (
        "BUG WITNESS [http_body.cj:363]: unguarded contentLength += chunkSize overflows Int64 before maxRequestBodySize check",
        "QF_LIA",
        """
        (declare-const contentLen Int)
        (declare-const chunkSize Int)
        (declare-const maxBody Int)
        (assert (= maxBody 2097152))
        (assert (<= 1 contentLen maxBody))
        (assert (<= 0 chunkSize 9223372036854775807))
        (assert (> (+ contentLen chunkSize) 9223372036854775807))
        """,
    )
    # NC-2: Dropping d0 <= 7 on 16-digit hex overflows signed Int64 (negative result!)
    yield (
        "NEGATIVE CONTROL: dropping d0<=7 in 16-digit fromHexStr yields negative signed Int64",
        "QF_BV",
        """
        (declare-const d0 (_ BitVec 64))
        (assert (bvule d0 #x000000000000000f))
        (assert (bvslt (bvshl d0 #x000000000000003c) #x0000000000000000))
        """,
    )
    # NC-3: Dropping MSB=0 check in WebSocket 64-bit length yields negative signed Int64
    yield (
        "NEGATIVE CONTROL: dropping (b0 & 0x80)==0 in WS 64-bit length yields negative Int64",
        "QF_BV",
        """
        (declare-const b0 (_ BitVec 8))
        (declare-const rest (_ BitVec 56))
        (assert (not (= (bvand b0 #x80) #x00)))
        (assert (bvslt (concat b0 rest) #x0000000000000000))
        """,
    )


def main():
    t0 = time.monotonic()
    proved = 0
    neg_ok = 0

    # Batch 1: Integer theorems (QF_NIA handles all linear + nonlinear products)
    int_thms = list(integer_obligations())
    lines = [f"(set-option :timeout {TIMEOUT})", "(set-logic QF_NIA)"]
    for _, var_names, hyp, conc in int_thms:
        lines.append("(push)")
        for v in var_names.split():
            lines.append(f"(declare-const {v} Int)")
        lines.append(f"(assert (and {hyp}))")
        lines.append("(check-sat)")  # must be sat (non-vacuous)
        lines.append(f"(assert (not {conc}))")
        lines.append("(check-sat)")  # must be unsat (proved)
        lines.append("(pop)")
    res_int = parse_results(solve_smt2("\n".join(lines)))
    assert len(res_int) == 2 * len(int_thms), f"Unexpected result count: {res_int}"
    for i, (name, _, _, _) in enumerate(int_thms):
        h_sat, n_unsat = res_int[2 * i], res_int[2 * i + 1]
        assert h_sat == "sat", f"{name}: hypotheses not SAT ({h_sat})"
        assert n_unsat == "unsat", f"{name}: negation not UNSAT ({n_unsat})"
        proved += 1
        print(f"[PASS] SMT-INT #{proved:02d}: {name}")

    # Batch 2: Bit-vector theorems (QF_BV)
    bv_thms = list(bitvector_obligations())
    lines = [f"(set-option :timeout {TIMEOUT})", "(set-logic QF_BV)"]
    for _, decls, hyp, conc in bv_thms:
        lines.append("(push)")
        lines.append(decls)
        lines.append(f"(assert (and {hyp}))")
        lines.append("(check-sat)")
        lines.append(f"(assert (not {conc}))")
        lines.append("(check-sat)")
        lines.append("(pop)")
    res_bv = parse_results(solve_smt2("\n".join(lines)))
    assert len(res_bv) == 2 * len(bv_thms), f"Unexpected BV result count: {res_bv}"
    for i, (name, _, _, _) in enumerate(bv_thms):
        h_sat, n_unsat = res_bv[2 * i], res_bv[2 * i + 1]
        assert h_sat == "sat", f"{name}: hypotheses not SAT ({h_sat})"
        assert n_unsat == "unsat", f"{name}: negation not UNSAT ({n_unsat})"
        proved += 1
        print(f"[PASS] SMT-BV  #{proved:02d}: {name}")

    # Batch 3: Negative controls / bug witnesses (must be SAT)
    for name, logic, body in negative_controls():
        script = f"(set-option :timeout {TIMEOUT})\n(set-logic {logic})\n{body}\n(check-sat)\n"
        res = parse_results(solve_smt2(script))
        assert res == ["sat"], f"{name}: expected SAT witness, got {res}"
        neg_ok += 1
        print(f"[PASS] SMT-NEG #{neg_ok:02d}: {name}")

    dt = time.monotonic() - t0
    print(f"[PASS] Z3 SMT summary: {proved} theorems proved + {neg_ok} negative controls SAT in {dt:.2f}s")
    return proved, neg_ok


if __name__ == "__main__":
    main()
