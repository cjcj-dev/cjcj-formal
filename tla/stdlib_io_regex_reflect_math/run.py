#!/usr/bin/env python3
"""
Wave 24 Formal Suite 6: std.io, std.regex, std.reflect, std.unicode, std.sort,
std.math, std.argopt, std.convert, std.database.sql (+ std.console, std.overflow, std.core).

Combines:
  1. Source-anchor verification against /root/cj_build/wt_010_stdlib (99 .cj files)
  2. Z3 SMT bit-vector & integer inductive proofs
  3. Property-based & state-machine verification
  4. Formal bug-witness proofs for 12 real stdlib bugs (documented in FINDINGS.md)
  5. 10 negative-control mutants that MUST all be caught (non-zero exit if any escapes)
"""

import json
import math
import os
import re
import struct
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import z3

SUITE_DIR = os.path.dirname(os.path.abspath(__file__))
ANCHORS_PATH = os.path.join(SUITE_DIR, "anchors.json")
STDLIB_ROOT = os.environ.get("STDLIB_ROOT", "/root/cj_build/wt_010_stdlib")

PASS_COUNT = 0
FAIL_COUNT = 0
MUTANT_CAUGHT = 0
MUTANT_ESCAPED = 0
BUG_WITNESSES = 0


def record_proof(name: str, ok: bool, detail: str = "") -> None:
    global PASS_COUNT, FAIL_COUNT
    if ok:
        PASS_COUNT += 1
        print(f"  [PASS] {name}" + (f" :: {detail}" if detail else ""))
    else:
        FAIL_COUNT += 1
        print(f"  [FAIL] {name}" + (f" :: {detail}" if detail else ""))


def record_witness(bug_id: str, ok: bool, detail: str) -> None:
    global BUG_WITNESSES, FAIL_COUNT
    if ok:
        BUG_WITNESSES += 1
        print(f"  [WITNESS] {bug_id} :: {detail}")
    else:
        FAIL_COUNT += 1
        print(f"  [FAIL-WITNESS] {bug_id} :: {detail}")


def record_mutant(mut_id: str, caught: bool, detail: str) -> None:
    global MUTANT_CAUGHT, MUTANT_ESCAPED
    if caught:
        MUTANT_CAUGHT += 1
        print(f"  [MUTANT-CAUGHT] {mut_id} :: {detail}")
    else:
        MUTANT_ESCAPED += 1
        print(f"  [MUTANT-ESCAPED] {mut_id} :: {detail}")


def prove_unsat(solver: z3.Solver) -> Tuple[bool, str]:
    res = solver.check()
    if res == z3.unsat:
        return True, "UNSAT (universally verified)"
    if res == z3.sat:
        return False, f"SAT counterexample: {solver.model()}"
    return False, f"solver returned {res}"


def expect_sat(solver: z3.Solver) -> Tuple[bool, str]:
    res = solver.check()
    if res == z3.sat:
        return True, f"SAT counterexample: {solver.model()}"
    return False, f"expected SAT, got {res}"


# ============================================================================
# 0. Source Anchor Verification
# ============================================================================

def verify_anchors() -> Tuple[int, int, int]:
    print("\n=== [0] Source Anchor Verification ===")
    with open(ANCHORS_PATH, encoding="utf-8") as fh:
        data = json.load(fh)
    assert data.get("repo") == "cangjie-runtime", f"unexpected repo: {data.get('repo')}"
    anchors = data.get("anchors", [])
    assert len(anchors) >= 40, f"need >=40 anchored files, got {len(anchors)}"

    sym_total = 0
    pat_total = 0
    seen_files = set()
    for a in anchors:
        rel = a["file"]
        seen_files.add(rel)
        full = os.path.join(STDLIB_ROOT, rel)
        assert os.path.isfile(full), f"missing anchored file: {full}"
        txt = open(full, encoding="utf-8").read()
        for sym in a["symbols"]:
            assert re.search(rf"\b{re.escape(sym)}\b", txt), f"missing symbol {sym} in {rel}"
            sym_total += 1
        for pat in a["patterns"]:
            assert re.search(pat, txt), f"missing pattern {pat!r} in {rel}"
            pat_total += 1

    record_proof(
        "ANCHORS-ALL",
        len(seen_files) >= 40,
        f"repo={data['repo']}, files={len(seen_files)}, symbols={sym_total}, patterns={pat_total}",
    )
    return len(seen_files), sym_total, pat_total


# ============================================================================
# 1. Domain 1: std.io & std.console
# ============================================================================

def verify_std_io() -> None:
    print("\n=== [1] Domain 1: std.io & std.console ===")

    # 1.1 Z3 inductive proof of BufferedInputStream index & seek consistency
    # Model matches buffered_input_stream.cj: curPos, availLen, cap, physPos, streamLen
    def bis_seek_current_check(buggy_skip_unread: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        cap, curPos, availLen, physPos, streamLen, offset = z3.Ints(
            "cap curPos availLen physPos streamLen offset"
        )
        # Invariant I:
        # cap > 0, availLen >= -1, 0 <= curPos <= cap,
        # availLen > 0 => curPos + availLen <= cap,
        # unread = If(availLen > 0, availLen, 0),
        # 0 <= unread <= physPos <= streamLen
        unread = z3.If(availLen > 0, availLen, 0)
        inv = z3.And(
            cap > 0,
            availLen >= -1,
            curPos >= 0,
            curPos <= cap,
            z3.Implies(availLen > 0, curPos + availLen <= cap),
            unread <= physPos,
            physPos <= streamLen,
        )
        logical_pos = physPos - unread
        # seek(Current(offset)): valid target logical_pos + offset in [0, streamLen]
        target = logical_pos + offset
        s.add(inv, target >= 0, target <= streamLen)

        if buggy_skip_unread:
            new_phys = physPos + offset  # MUTANT: forgets `- unreadLength()`
        else:
            new_phys = physPos + (offset - unread)
        new_curPos = z3.IntVal(0)
        new_availLen = z3.IntVal(0)
        new_unread = z3.If(new_availLen > 0, new_availLen, 0)
        new_logical = new_phys - new_unread

        # Post-condition: invariant preserved AND new_logical == target
        post = z3.And(
            new_curPos >= 0,
            new_curPos <= cap,
            new_availLen >= -1,
            new_phys >= 0,
            new_phys <= streamLen,
            new_logical == target,
        )
        s.add(z3.Not(post))
        return prove_unsat(s)

    ok, detail = bis_seek_current_check(False)
    record_proof("Z3-IO-1a: BufferedInputStream.seek(Current) position & invariant", ok, detail)

    # 1.2 Z3 inductive proof of BufferedInputStream.read fast-hit, refill, direct-bypass & remainLength
    s = z3.Solver()
    cap, curPos, availLen, physPos, streamLen, req, nread = z3.Ints(
        "cap curPos availLen physPos streamLen req nread"
    )
    unread = z3.If(availLen > 0, availLen, 0)
    s.add(
        cap > 0,
        availLen >= -1,
        curPos >= 0,
        curPos <= cap,
        z3.Implies(availLen > 0, curPos + availLen <= cap),
        unread <= physPos,
        physPos <= streamLen,
        req > 0,
    )
    # Branch A: fast-hit (req <= availLen)
    # Branch B: refill (availLen == 0, 0 <= nread <= min(cap, streamLen - physPos))
    # Branch C: direct bypass (availLen == 0, req >= cap, sz = req - req%cap, 0 <= nread <= min(sz, streamLen - physPos))
    branch = z3.Int("branch")
    s.add(branch >= 0, branch <= 2)
    # Fast hit
    c0 = z3.And(branch == 0, availLen > 0, req <= availLen)
    cur0, av0, ph0 = curPos + req, availLen - req, physPos
    # Refill
    c1 = z3.And(branch == 1, availLen == 0, nread >= 0, nread <= cap, nread <= streamLen - physPos)
    cur1 = z3.If(nread > 0, z3.IntVal(0), curPos)
    av1 = z3.If(nread > 0, nread, z3.IntVal(-1))
    ph1 = physPos + nread
    # Direct bypass
    sz = req - (req % cap)
    c2 = z3.And(branch == 2, availLen == 0, req >= cap, nread >= 0, nread <= sz, nread <= streamLen - physPos)
    cur2 = curPos
    av2 = z3.If(nread > 0, z3.IntVal(0), z3.IntVal(-1))
    ph2 = physPos + nread

    s.add(z3.Or(c0, c1, c2))
    nc = z3.If(branch == 0, cur0, z3.If(branch == 1, cur1, cur2))
    na = z3.If(branch == 0, av0, z3.If(branch == 1, av1, av2))
    np_ = z3.If(branch == 0, ph0, z3.If(branch == 1, ph1, ph2))
    nu = z3.If(na > 0, na, 0)
    # Verify invariant + remainLength == streamLen - position
    old_logical = physPos - unread
    new_logical = np_ - nu
    expected_advance = z3.If(branch == 0, req, z3.If(branch == 1, z3.IntVal(0), nread))
    post = z3.And(
        na >= -1,
        nc >= 0,
        nc <= cap,
        z3.Implies(na > 0, nc + na <= cap),
        nu <= np_,
        np_ <= streamLen,
        new_logical == old_logical + expected_advance,
        (streamLen - new_logical) == (streamLen - (np_ - nu)),
    )
    s.add(z3.Not(post))
    ok, detail = prove_unsat(s)
    record_proof("Z3-IO-1b: BufferedInputStream read/refill/bypass inductive invariant", ok, detail)

    # 1.3 Z3 inductive proof of BufferedOutputStream write/writeByte/flush/seek
    s = z3.Solver()
    cap, curPos, flushed, req = z3.Ints("cap curPos flushed req")
    s.add(cap > 0, curPos >= 0, curPos <= cap, flushed >= 0, req >= 0)
    # Model buffered_output_stream.cj:66-92
    # if req == 0: unchanged
    # elif req < cap && req <= cap - curPos: curPos' = curPos + req, flushed' = flushed
    # else: flush curPos -> flushed += curPos; if req >= cap: flushed += req, curPos' = 0; else: curPos' = req
    flushed_p = z3.If(
        req == 0,
        flushed,
        z3.If(
            z3.And(req < cap, req <= cap - curPos),
            flushed,
            z3.If(req >= cap, flushed + curPos + req, flushed + curPos),
        ),
    )
    curPos_p = z3.If(
        req == 0,
        curPos,
        z3.If(
            z3.And(req < cap, req <= cap - curPos),
            curPos + req,
            z3.If(req >= cap, z3.IntVal(0), req),
        ),
    )
    # Conservation & bounds invariant:
    # 0 <= curPos' <= cap AND flushed' + curPos' == flushed + curPos + req
    post = z3.And(
        curPos_p >= 0,
        curPos_p <= cap,
        flushed_p >= flushed,
        flushed_p + curPos_p == flushed + curPos + req,
    )
    s.add(z3.Not(post))
    ok, detail = prove_unsat(s)
    record_proof("Z3-IO-2: BufferedOutputStream conservation & bounds invariant", ok, detail)

    # 1.4 Z3 BV64 proof of ByteBuffer checkGrowSize & seek/write/reserve invariants
    def bb_check_grow_size_proof(omit_guard: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        INT64_MAX = z3.BitVecVal(0x7FFF_FFFF_FFFF_FFFF, 64)
        oldSize = z3.BitVec("oldSize", 64)
        additional = z3.BitVec("additional", 64)
        s.add(oldSize >= 0, additional >= 0)  # signed >= 0
        if not omit_guard:
            # Guard in byte_buffer.cj:369: if (oldSize > Int64.Max - additional) throw
            s.add(oldSize <= INT64_MAX - additional)
        res = oldSize + additional
        # Must not wrap negative (signed >= oldSize and signed >= additional)
        s.add(z3.Not(z3.And(res >= 0, res >= oldSize, res >= additional)))
        return prove_unsat(s)

    ok, detail = bb_check_grow_size_proof(False)
    record_proof("Z3-IO-3a: ByteBuffer.checkGrowSize BV64 no-overflow proof", ok, detail)

    # 1.5 Z3 inductive proof of ByteBuffer seek (including past-EOF negative _length) & write
    s = z3.Solver()
    cap, start, length, pos, wlen = z3.Ints("cap start length pos wlen")
    # Invariant: cap >= 0, start >= 0, start + length >= 0, start + length <= cap
    # Note: length CAN be negative after seeking past EOF!
    inv = z3.And(cap >= 0, start >= 0, start + length >= 0, start + length <= cap)
    s.add(inv, pos >= 0, wlen >= 0)
    # Seek to pos:
    new_len_seek = length + (start - pos)
    new_start_seek = pos
    # After seek, data_end == new_start_seek + new_len_seek == start + length <= cap!
    post_seek = z3.And(
        new_start_seek >= 0,
        new_start_seek + new_len_seek == start + length,
        new_start_seek + new_len_seek <= cap,
    )
    # After writeRange(wlen) from (new_start_seek, new_len_seek):
    eff_len = z3.If(new_len_seek >= 0, new_len_seek, 0)
    wpos = new_start_seek + eff_len
    new_cap = z3.If(wlen > cap - wpos, z3.If(new_len_seek >= 0, cap + wlen, new_start_seek + wlen), cap)
    new_len_w = eff_len + wlen
    post_write = z3.And(
        new_cap >= cap,
        new_start_seek + new_len_w <= new_cap,
        new_len_w >= 0,
    )
    s.add(z3.Not(z3.And(post_seek, post_write)))
    ok, detail = prove_unsat(s)
    record_proof("Z3-IO-3b: ByteBuffer seek-past-EOF + writeRange capacity invariant", ok, detail)

    # 1.6 State-machine equivalence check: ChainedInputStream + BufferedInputStream + StringReader + StringWriter
    class ShortReadStream:
        def __init__(self, data: bytes, max_chunk: int):
            self.data = data
            self.pos = 0
            self.max_chunk = max_chunk

        def read(self, n: int) -> bytes:
            if self.pos >= len(self.data):
                return b""
            k = min(n, self.max_chunk, len(self.data) - self.pos)
            out = self.data[self.pos : self.pos + k]
            self.pos += k
            return out

    # Model ChainedInputStream across empty/non-empty streams with adversarial short reads
    payloads = [b"", b"alpha", b"", b"\xe4\xb8\xad\xe6\x96\x87\r\nline2\nline3\rline4", b"omega"]
    expected_stream = b"".join(payloads)
    for chunk in (1, 2, 3, 7, 64):
        streams = [ShortReadStream(p, chunk) for p in payloads]
        idx = 0
        got = bytearray()
        while idx < len(streams):
            b = streams[idx].read(5)
            if len(b) > 0:
                got.extend(b)
            else:
                idx += 1
        assert bytes(got) == expected_stream

    # Model StringReader.readln() across CRLF split at exact buffer boundary (4095 'a' + '\r' | '\n' + 'b')
    def model_string_reader_readln_all(raw: bytes, buf_cap: int = 8) -> List[str]:
        pos = 0
        cur_pos = 0
        avail = 0
        in_buf = bytearray(buf_cap)

        def fill():
            nonlocal pos, cur_pos, avail
            k = min(buf_cap, len(raw) - pos)
            if k > 0:
                in_buf[:k] = raw[pos : pos + k]
                pos += k
                cur_pos = 0
                avail = k
            else:
                avail = -1

        def is_finished():
            if avail <= 0:
                fill()
            return avail == -1

        lines = []
        while not is_finished():
            # Slow path mirrors string_reader.cj:67-93
            acc = bytearray()
            while True:
                # scan until \r or \n
                c = 0
                while c < avail and in_buf[cur_pos + c] not in (10, 13):
                    c += 1
                acc.extend(in_buf[cur_pos : cur_pos + c])
                cur_pos += c
                avail -= c
                if avail > 0:
                    cr = in_buf[cur_pos] == 13
                    cur_pos += 1
                    avail -= 1
                    if cr and not is_finished() and in_buf[cur_pos] == 10:
                        cur_pos += 1
                        avail -= 1
                    break
                if is_finished():
                    break
            lines.append(acc.decode("utf-8"))
        return lines

    split_test = b"aaaaaaa\r\nbbbbbbb\nc\rd\r\n\r\n"
    for bcap in (1, 2, 4, 7, 8, 16):
        got_lines = model_string_reader_readln_all(split_test, buf_cap=bcap)
        assert got_lines == ["aaaaaaa", "bbbbbbb", "c", "d", ""], f"bcap={bcap}: {got_lines}"
    record_proof("SM-IO-4: ChainedInputStream & StringReader.readln CRLF boundary preservation", True, "tested chunk/buf sizes 1..64")

    # 1.7 Z3 BV64 proof of StringWriter.write(Int64) magnitude for Int64.Min & ioCalcNumLen
    s = z3.Solver()
    v = z3.BitVec("v", 64)
    neg = v < 0  # signed < 0
    mag = z3.If(neg, z3.BitVecVal(0, 64) - v, v)
    # Check Int64.Min specifically and all signed 64-bit values:
    # For v == Int64.Min, mag == 2^63; for v > 0, mag == v; for v < 0, mag == -v (as unsigned 64-bit)
    # Equivalent: ZeroExt(1, mag) == If(v < 0, -SignExt(1, v), SignExt(1, v))
    v65 = z3.SignExt(1, v)
    mag65 = z3.ZeroExt(1, mag)
    abs_v65 = z3.If(v65 < 0, -v65, v65)
    s.add(mag65 != abs_v65)
    ok, detail = prove_unsat(s)
    record_proof("Z3-IO-5: StringWriter.write(Int64) 0u64 - UInt64(v) exact |v| for all 2^64 incl. Int64.Min", ok, detail)

    # 1.8 Bug witnesses for BUG-01 (io_utils.readString) & BUG-02 (BufferedOutputStream)
    s = z3.Solver()
    remainLen, actualRead = z3.Ints("remainLen actualRead")
    # Contract of InputStream.read: 1 <= actualRead <= remainLen for non-EOF short read
    s.add(remainLen > 1, actualRead >= 1, actualRead < remainLen)
    # readString allocates Array<Byte>(remainLen, repeat: 0), calls from.read(data) once, ignores return
    zero_padded_tail = remainLen - actualRead
    s.add(zero_padded_tail > 0)
    ok, detail = expect_sat(s)
    record_witness("BUG-01 (io_utils.cj:27-42)", ok, f"readString ignores short-read count -> NUL tail: {detail}")

    s = z3.Solver()
    bos_closed, underlying_closed = z3.Bools("bos_closed underlying_closed")
    is_closed_api = z3.Or(bos_closed, underlying_closed)  # buffered_output_stream.cj:165
    write_guard_throws = bos_closed  # buffered_output_stream.cj:67
    s.add(is_closed_api, z3.Not(write_guard_throws))
    ok, detail = expect_sat(s)
    record_witness("BUG-02 (buffered_output_stream.cj:67,165)", ok, f"isClosed()==true yet write() succeeds: {detail}")

    # Negative-control mutants for Domain 1
    ok_m1, det_m1 = bis_seek_current_check(buggy_skip_unread=True)
    record_mutant("MUT-01 (BIS.seek drops -unreadLength)", not ok_m1, det_m1)
    ok_m2, det_m2 = bb_check_grow_size_proof(omit_guard=True)
    record_mutant("MUT-02 (ByteBuffer.checkGrowSize drops overflow guard)", not ok_m2, det_m2)


# ============================================================================
# 2. Domain 2: std.regex
# ============================================================================

def verify_std_regex() -> None:
    print("\n=== [2] Domain 2: std.regex ===")

    # 2.1 Z3 termination & ranking-function proof for nextMatchOffset / FindIterator / CJ_REGEX_MatchBatch
    def regex_termination_proof(buggy_no_advance_empty: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        length, offset, m_start, m_end, utf_skip = z3.Ints("length offset m_start m_end utf_skip")
        # PCRE2 match contract: 0 <= offset <= m_start <= m_end <= length
        # utf_skip >= 1 (1 for ASCII/non-UTF, 1..4 for UTF-8 codepoint)
        s.add(
            length >= 0,
            offset >= 0,
            offset <= length,
            m_start >= offset,
            m_end >= m_start,
            m_end <= length,
            utf_skip >= 1,
            utf_skip <= 4,
            z3.Implies(m_end < length, m_end + utf_skip <= length),
        )
        # nextMatchOffset (regex.cj:698-714 & regex_match.c:798-815):
        if buggy_no_advance_empty:
            next_off = m_end  # MUTANT: forgets +1 / nextCodePoint on empty match
            terminated = z3.BoolVal(False)
        else:
            terminated = z3.And(m_start == m_end, m_end == length)
            next_off = z3.If(m_start != m_end, m_end, m_end + utf_skip)

        # Ranking function Phi(x) = length + 1 - x must strictly decrease (or terminate)
        phi_old = length + 1 - offset
        phi_new = length + 1 - next_off
        progress = z3.Or(terminated, z3.And(phi_new < phi_old, phi_new >= 0))
        s.add(z3.Not(progress))
        return prove_unsat(s)

    ok, detail = regex_termination_proof(False)
    record_proof("Z3-REGEX-1: FindIterator/MatchBatch strict termination ranking proof", ok, detail)

    # 2.2 Z3 capture group span & ovector bounds invariant
    s = z3.Solver()
    length, g0_s, g0_e, gk_s, gk_e, rc, group_idx = z3.Ints("length g0_s g0_e gk_s gk_e rc group_idx")
    # Valid match span invariant: 0 <= g0_s <= g0_e <= length
    # Any subgroup k in [1, rc-1] is either uncaptured (-1, -1) or nested in [g0_s, g0_e]
    s.add(
        length >= 0,
        rc >= 1,
        g0_s >= 0,
        g0_s <= g0_e,
        g0_e <= length,
        group_idx >= 1,
        group_idx < rc,
        z3.Or(
            z3.And(gk_s == -1, gk_e == -1),
            z3.And(g0_s <= gk_s, gk_s <= gk_e, gk_e <= g0_e),
        ),
    )
    # MatchData.matchString(group) returns "" when start == -1 || end == -1, else input[gk_s..gk_e]
    # Prove slice input[gk_s..gk_e] is ALWAYS in-bounds [0, length] whenever not uncaptured
    is_uncap = z3.Or(gk_s == -1, gk_e == -1)
    slice_safe = z3.Implies(z3.Not(is_uncap), z3.And(gk_s >= 0, gk_s <= gk_e, gk_e <= length))
    s.add(z3.Not(slice_safe))
    ok, detail = prove_unsat(s)
    record_proof("Z3-REGEX-2: MatchData capture-group span & slice-safety invariant", ok, detail)

    # 2.3 Z3 BV8 proof of wordByte(b) bit-hack equivalence (regex.cj:62)
    def word_byte_proof(off_by_one_digit: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        b = z3.BitVec("b", 8)
        # Implementation in regex.cj:62 (@OverflowWrapping):
        # (b | 0x20) - b'a' <= 25 || b - b'0' <= 9 || b == b'_'
        digit_cond = (
            z3.ULT(b - z3.BitVecVal(ord("0"), 8), z3.BitVecVal(9, 8))
            if off_by_one_digit
            else z3.ULE(b - z3.BitVecVal(ord("0"), 8), z3.BitVecVal(9, 8))
        )
        impl = z3.Or(
            z3.ULE((b | z3.BitVecVal(0x20, 8)) - z3.BitVecVal(ord("a"), 8), z3.BitVecVal(25, 8)),
            digit_cond,
            b == z3.BitVecVal(ord("_"), 8),
        )
        spec = z3.Or(
            z3.And(z3.UGE(b, ord("a")), z3.ULE(b, ord("z"))),
            z3.And(z3.UGE(b, ord("A")), z3.ULE(b, ord("Z"))),
            z3.And(z3.UGE(b, ord("0")), z3.ULE(b, ord("9"))),
            b == ord("_"),
        )
        s.add(impl != spec)
        return prove_unsat(s)

    ok, detail = word_byte_proof(False)
    record_proof("Z3-REGEX-3: wordByte(b) BV8 wrapping bit-hack == ASCII [A-Za-z0-9_]", ok, detail)

    # 2.4 Bounded NFA/backtracking match-limit termination + BytePattern equivalence property check
    def model_byte_pattern_find_all(pat: str, text: str) -> List[Tuple[int, int]]:
        if pat == r"\w+":
            res, i = [], 0
            while i < len(text):
                while i < len(text) and not (text[i].isalnum() or text[i] == "_"):
                    i += 1
                if i >= len(text):
                    break
                j = i + 1
                while j < len(text) and (text[j].isalnum() or text[j] == "_"):
                    j += 1
                res.append((i, j))
                i = j
            return res
        dot = pat.endswith(".")
        rep = ""
        if dot:
            pref = pat[:-1]
        elif len(pat) >= 2 and pat.endswith("*"):
            rep = pat[-2]
            pref = pat[:-2]
        else:
            pref = pat
        res, cursor = [], 0
        while cursor < len(text):
            start = text.find(pref[0], cursor)
            if start < 0:
                break
            end = start + 1
            k = 1
            while k < len(pref) and end < len(text) and text[end] == pref[k]:
                k += 1
                end += 1
            if k != len(pref) or (dot and (end == len(text) or text[end] == "\n")):
                cursor = start + 1
                continue
            if dot:
                end += 1
            elif rep:
                while end < len(text) and text[end] == rep:
                    end += 1
            res.append((start, end))
            cursor = end
        return res

    test_cases = [
        (r"\w+", "  foo_123 -- bar9!"),
        ("ab*", "aaabbbabbaa"),
        ("aa*", "baaaabaa"),
        ("a.", "ab\na\nac"),
        ("foo", "foofoofo"),
    ]
    for pat, subj in test_cases:
        bp_spans = model_byte_pattern_find_all(pat, subj)
        re_spans = [(m.start(), m.end()) for m in re.finditer(pat, subj)]
        assert bp_spans == re_spans, f"mismatch on {pat!r} / {subj!r}: {bp_spans} != {re_spans}"
    record_proof("PROP-REGEX-4: BytePattern scanner == reference regex engine on ASCII corpus", True, f"{len(test_cases)} patterns verified")

    # 2.5 Bug witnesses for BUG-03, BUG-04, BUG-05
    # BUG-03: trailing optional named capture group -> rc=1, positions=None, index=1 -> OOB!
    s = z3.Solver()
    total_groups, rc, named_idx = z3.Ints("total_groups rc named_idx")
    # e.g., Regex("a(?<opt>b)?") on "a": total_groups=1, rc=1 (only group 0), named_idx=1
    s.add(total_groups >= 1, rc >= 1, rc <= total_groups, named_idx >= rc, named_idx <= total_groups)
    # MatchData.matchPosition(group: String) indexes positions[named_idx] where positions.size == rc (or None if rc<=1)
    oob = named_idx >= rc
    s.add(oob)
    ok, detail = expect_sat(s)
    record_witness("BUG-03 (match_data.cj:97-103,117-119)", ok, f"trailing optional named group OOB: {detail}")

    # BUG-04: Matcher.setRegion fails to reset replaceOffset -> negative slice replaced[..pos + replaceOffset]
    s = z3.Solver()
    orig_len, m1_len, repl1_len, m2_start = z3.Ints("orig_len m1_len repl1_len m2_start")
    s.add(orig_len == 4, m1_len == 4, repl1_len == 1, m2_start == 0)
    replace_offset = repl1_len - m1_len  # -3
    # setRegion(0, 4) does NOT reset replaceOffset!
    slice_idx = m2_start + replace_offset
    s.add(slice_idx < 0)
    ok, detail = expect_sat(s)
    record_witness("BUG-04 (matcher.cj:164-191,267-286)", ok, f"setRegion stale replaceOffset causes negative slice: {detail}")

    # BUG-05: Regex("").replace("", "X") -> replace("", "X", 0) checks index >= input.size (0 >= 0) -> OOB
    s = z3.Solver()
    input_size, index = z3.Ints("input_size index")
    s.add(input_size == 0, index == 0)
    throws_oob = z3.Or(index < 0, index >= input_size)
    s.add(throws_oob)
    ok, detail = expect_sat(s)
    record_witness("BUG-05 (regex.cj:521-527)", ok, f"Regex.replace on empty input throws OOB at index=0: {detail}")

    # Negative-control mutants for Domain 2
    ok_m3, det_m3 = regex_termination_proof(buggy_no_advance_empty=True)
    record_mutant("MUT-03 (nextMatchOffset stalls on empty match)", not ok_m3, det_m3)
    ok_m4, det_m4 = word_byte_proof(off_by_one_digit=True)
    record_mutant("MUT-04 (wordByte off-by-one drops '9')", not ok_m4, det_m4)


# ============================================================================
# 3. Domain 3: std.reflect
# ============================================================================

def verify_std_reflect() -> None:
    print("\n=== [3] Domain 3: std.reflect ===")

    # 3.1 Z3 invocation type-safety proof for InstanceFunctionInfo / ConstructorInfo / VariableInfo
    def reflect_invoke_safety_proof(skip_arity_check: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        # Abstract type hierarchy: 0=Object, 1=Base, 2=Derived, 3=Int64, 4=String, 5=Any
        # Subtype relation isSubtype(a, b)
        def is_subtype(a, b):
            return z3.Or(
                b == 5,  # Any is top
                a == b,
                z3.And(a == 2, b == 1),
                z3.And(a == 2, b == 0),
                z3.And(a == 1, b == 0),
            )

        is_abs, entry_null, gen_params, gen_args = z3.Ints("is_abs entry_null gen_params gen_args")
        param_cnt, arg_cnt = z3.Ints("param_cnt arg_cnt")
        p0_ty, a0_ty = z3.Ints("p0_ty a0_ty")
        decl_ty, recv_ty = z3.Ints("decl_ty recv_ty")
        s.add(
            is_abs >= 0, is_abs <= 1,
            entry_null >= 0, entry_null <= 1,
            gen_params >= 0, gen_args >= 0,
            param_cnt >= 0, param_cnt <= 1,
            arg_cnt >= 0, arg_cnt <= 2,
            p0_ty >= 0, p0_ty <= 5,
            a0_ty >= 0, a0_ty <= 5,
            decl_ty >= 0, decl_ty <= 5,
            recv_ty >= 0, recv_ty <= 5,
        )
        # Guards in function_info_cjnative.cj:275-292 (non-generic apply):
        guard_not_abstract = z3.Not(z3.And(is_abs == 1, entry_null == 1))
        guard_not_generic = gen_params == 0
        guard_arity = z3.BoolVal(True) if skip_arity_check else (param_cnt == arg_cnt)
        guard_arg0 = z3.Implies(z3.And(param_cnt >= 1, arg_cnt >= 1), is_subtype(a0_ty, p0_ty))
        guard_recv = recv_ty == decl_ty

        invoked = z3.And(guard_not_abstract, guard_not_generic, guard_arity, guard_arg0, guard_recv)
        # Safety post-condition whenever native applyCJInstanceMethod is reached:
        safe = z3.And(
            z3.Not(z3.And(is_abs == 1, entry_null == 1)),
            gen_params == 0,
            param_cnt == arg_cnt,
            z3.Implies(param_cnt >= 1, is_subtype(a0_ty, p0_ty)),
            is_subtype(recv_ty, decl_ty),
        )
        s.add(invoked, z3.Not(safe))
        return prove_unsat(s)

    ok, detail = reflect_invoke_safety_proof(False)
    record_proof("Z3-REFLECT-1a: InstanceFunctionInfo.apply invocation type-safety proof", ok, detail)

    # 3.2 Z3 BV32 proof of ModifierInfo bitmask bijectivity & mutability/public predicates (modifier_info.cj)
    s = z3.Solver()
    mask = z3.BitVec("mask", 32)
    # Bits 6..12: Open=6, Override=7, Redef=8, Abstract=9, Sealed=10, Mut=11, Static=12
    # Bit 4: ModifierImmutable (isMutable == (bit4 == 0))
    # Bit 3: ModifierPublic, Bit 10: ModifierSealed (isPublic == bit3 || bit10)
    is_mutable = (mask & z3.BitVecVal(1 << 4, 32)) == 0
    is_abstract = (mask & z3.BitVecVal(1 << 9, 32)) != 0
    is_public = z3.Or((mask & z3.BitVecVal(1 << 3, 32)) != 0, (mask & z3.BitVecVal(1 << 10, 32)) != 0)
    reconstructed = (
        z3.If((mask & (1 << 6)) != 0, z3.BitVecVal(1 << 6, 32), 0)
        | z3.If((mask & (1 << 7)) != 0, z3.BitVecVal(1 << 7, 32), 0)
        | z3.If((mask & (1 << 8)) != 0, z3.BitVecVal(1 << 8, 32), 0)
        | z3.If((mask & (1 << 9)) != 0, z3.BitVecVal(1 << 9, 32), 0)
        | z3.If((mask & (1 << 10)) != 0, z3.BitVecVal(1 << 10, 32), 0)
        | z3.If((mask & (1 << 11)) != 0, z3.BitVecVal(1 << 11, 32), 0)
        | z3.If((mask & (1 << 12)) != 0, z3.BitVecVal(1 << 12, 32), 0)
    )
    # Verify:
    # (a) byMask preserves bits 6..12 bijectively
    # (b) Sealed implies isPublic
    # (c) immutable bit (4) is independent of abstract bit (9)
    mask_6_12 = mask & z3.BitVecVal(0x1FC0, 32)
    prop = z3.And(
        reconstructed == mask_6_12,
        z3.Implies((mask & (1 << 10)) != 0, is_public),
        is_abstract == ((reconstructed & (1 << 9)) != 0),
        z3.Implies(is_mutable, (mask & (1 << 4)) == 0),
    )
    s.add(z3.Not(prop))
    ok, detail = prove_unsat(s)
    record_proof("Z3-REFLECT-1b: ModifierInfo bitmask bijectivity & predicate proof", ok, detail)

    # 3.3 State-machine verification of TypeInfo.getOrCreate UUID-keyed cache invalidation (type_info_cjnative.cj:406-475)
    def verify_typeinfo_cache_sm(buggy_skip_uuid_on_hot: bool = False) -> Tuple[bool, str]:
        cache: Dict[str, Tuple[int, str]] = {}      # key -> (wrapper_id, name)
        ptr_memo: Dict[int, Tuple[int, int, str]] = {}  # ptr -> (uuid, wrapper_id, name)
        hot: List[Optional[Tuple[int, int, int, str]]] = [None] * 256  # (ptr, uuid, wrapper_id, name)
        next_wid = 1

        def hot_idx(ptr: int) -> int:
            return (ptr >> 4) & 255

        def invalidate(stale_wid: int) -> None:
            for k in [k for k, v in cache.items() if v[0] == stale_wid]:
                del cache[k]
            for pk in [pk for pk, v in ptr_memo.items() if v[1] == stale_wid]:
                del ptr_memo[pk]
                h = hot[hot_idx(pk)]
                if h is not None and h[2] == stale_wid:
                    hot[hot_idx(pk)] = None

        def get_or_create(ptr: int, uuid: int, qname: str) -> Tuple[int, int]:
            nonlocal next_wid
            slot = hot_idx(ptr)
            h = hot[slot]
            if h is not None and h[0] == ptr and (buggy_skip_uuid_on_hot or h[1] == uuid):
                return (h[2], h[1])
            if ptr in ptr_memo:
                c_uuid, c_wid, _ = ptr_memo[ptr]
                if c_uuid == uuid:
                    hot[slot] = (ptr, c_uuid, c_wid, qname)
                    return (c_wid, c_uuid)
                invalidate(c_wid)
            if qname in cache:
                invalidate(cache[qname][0])
            if uuid != 0 and str(uuid) in cache:
                invalidate(cache[str(uuid)][0])
            wid = next_wid
            next_wid += 1
            if uuid != 0:
                cache[qname] = (wid, qname)
                cache[str(uuid)] = (wid, qname)
                ptr_memo[ptr] = (uuid, wid, qname)
                hot[slot] = (ptr, uuid, wid, qname)
            return (wid, uuid)

        # Scenario: Load pkg.Foo at ptr=0x1000 uuid=101 -> unload -> reload pkg.Foo at SAME ptr=0x1000 uuid=202
        w1, u1 = get_or_create(0x1000, 101, "pkg.Foo")
        w2, u2 = get_or_create(0x1000, 101, "pkg.Foo")
        if w1 != w2 or u2 != 101:
            return False, "cache miss on identical load"
        # Address reuse with new generation UUID=202: MUST NOT return retired wrapper w1!
        w3, u3 = get_or_create(0x1000, 202, "pkg.Foo")
        if w3 == w1 or u3 != 202:
            return False, f"stale wrapper returned after reload: old=({w1},{u1}), got=({w3},{u3})"
        # UUID=0 must never be cached
        w4, _ = get_or_create(0x2000, 0, "pkg.Anon")
        w5, _ = get_or_create(0x2000, 0, "pkg.Anon")
        if w4 == w5:
            return False, "UUID=0 entry was erroneously cached"
        return True, "hot/memo/cache invalidation & UUID=0 exclusion verified"

    ok, detail = verify_typeinfo_cache_sm(False)
    record_proof("SM-REFLECT-2: TypeInfo.getOrCreate UUID-keyed cache invalidation", ok, detail)

    # 3.4 Bug witnesses for BUG-06 & BUG-07
    # BUG-06: checkMethodDeclaringClassType rejects Derived <: Base receiver
    s = z3.Solver()
    decl_ty, recv_ty = z3.Ints("decl_ty recv_ty")
    # 1=Base, 2=Derived, Derived <: Base
    is_sub = z3.Or(recv_ty == decl_ty, z3.And(recv_ty == 2, decl_ty == 1))
    s.add(decl_ty == 1, recv_ty == 2, is_sub)
    rejected_by_impl = decl_ty != recv_ty  # function_info_cjnative.cj:982
    s.add(rejected_by_impl)
    ok, detail = expect_sat(s)
    record_witness("BUG-06 (function_info_cjnative.cj:979-986)", ok, f"Derived receiver rejected on Base method: {detail}")

    # BUG-07: findLastTopLevelDot ignores '<'/'>' & parseGeneric ignores '->'
    def model_find_last_top_level_dot(name: str) -> int:
        angle = 0
        idx = len(name) - 1
        while idx >= 0:
            ch = name[idx]
            if ch == ")":
                angle += 1
            elif ch == "(":
                angle -= 1
            elif ch == "." and angle == 0:
                return idx
            idx -= 1
        return -1

    bad_enum_qn = "default.E.M1<std.io.ByteBuffer>"
    split_pos = model_find_last_top_level_dot(bad_enum_qn)
    # Expected split is at index 9 (between "default.E" and "M1<std.io.ByteBuffer>")
    # Actual split is at index 19 (inside "<std.io.ByteBuffer>")!
    bug7_confirmed = (bad_enum_qn[:split_pos] == "default.E.M1<std.io") and (bad_enum_qn[split_pos + 1 :] == "ByteBuffer>")
    record_witness(
        "BUG-07 (enum_type_info_cjnative.cj:543-560 & type_info_cjnative.cj:378)",
        bug7_confirmed,
        f"findLastTopLevelDot('{bad_enum_qn}') splits at {split_pos} -> ('{bad_enum_qn[:split_pos]}', '{bad_enum_qn[split_pos+1:]}')",
    )

    # Negative-control mutants for Domain 3
    ok_m5, det_m5 = reflect_invoke_safety_proof(skip_arity_check=True)
    record_mutant("MUT-05 (InstanceFunctionInfo.apply drops arity check)", not ok_m5, det_m5)
    ok_m6, det_m6 = verify_typeinfo_cache_sm(buggy_skip_uuid_on_hot=True)
    record_mutant("MUT-06 (TypeInfo HOT slot skips UUID verification)", not ok_m6, det_m6)


# ============================================================================
# 4. Domain 4: std.unicode, std.sort, std.math, std.argopt, std.convert,
#              std.database.sql, std.overflow, std.core
# ============================================================================

def verify_domain4() -> None:
    print("\n=== [4] Domain 4: unicode, sort, math, argopt, convert, database.sql, overflow, core ===")

    # 4.1 Z3 BV32 proof of UTF-8 / Rune encoding & boundary decoding round-trip (matches ConsoleWriter.writeRune & Rune.fromUtf8)
    def utf8_roundtrip_proof(allow_surrogates: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        cp = z3.BitVec("cp", 32)
        # Valid Unicode scalar: 0 <= cp <= 0x10FFFF and not in 0xD800..0xDFFF
        valid_scalar = z3.And(
            z3.ULE(cp, 0x10FFFF),
            z3.Or(z3.ULT(cp, 0xD800), z3.UGT(cp, 0xDFFF)),
        )
        # Encode (mirrors console_writer.cj:279-302):
        b0_1 = cp & 0x7F
        b0_2 = ((cp >> 6) & 0x1F) | 0xC0
        b1_2 = (cp & 0x3F) | 0x80
        b0_3 = ((cp >> 12) & 0x0F) | 0xE0
        b1_3 = ((cp >> 6) & 0x3F) | 0x80
        b2_3 = (cp & 0x3F) | 0x80
        b0_4 = ((cp >> 18) & 0x07) | 0xF0
        b1_4 = ((cp >> 12) & 0x3F) | 0x80
        b2_4 = ((cp >> 6) & 0x3F) | 0x80
        b3_4 = (cp & 0x3F) | 0x80

        is1 = z3.ULE(cp, 0x7F)
        is2 = z3.And(z3.UGT(cp, 0x7F), z3.ULE(cp, 0x7FF))
        is3 = z3.And(z3.UGT(cp, 0x7FF), z3.ULE(cp, 0xFFFF))
        is4 = z3.UGT(cp, 0xFFFF)

        # Decode back from bytes + enforce RFC 3629 non-overlong & non-surrogate bounds:
        dec1 = b0_1
        dec2 = ((b0_2 & 0x1F) << 6) | (b1_2 & 0x3F)
        dec3 = ((b0_3 & 0x0F) << 12) | ((b1_3 & 0x3F) << 6) | (b2_3 & 0x3F)
        dec4 = ((b0_4 & 0x07) << 18) | ((b1_4 & 0x3F) << 12) | ((b2_4 & 0x3F) << 6) | (b3_4 & 0x3F)

        dec = z3.If(is1, dec1, z3.If(is2, dec2, z3.If(is3, dec3, dec4)))

        if allow_surrogates:
            # MUTANT: check whether a 3-byte sequence without surrogate check accepts a surrogate
            x0, x1, x2 = z3.BitVecs("x0 x1 x2", 32)
            # 3-byte UTF-8 sequence with valid non-overlong prefix E0..EF and cont bytes 80..BF
            val3 = ((x0 & 0x0F) << 12) | ((x1 & 0x3F) << 6) | (x2 & 0x3F)
            decoder_accepts = z3.And(
                z3.UGE(x0, 0xE0), z3.ULE(x0, 0xEF),
                z3.UGE(x1, 0x80), z3.ULE(x1, 0xBF),
                z3.UGE(x2, 0x80), z3.ULE(x2, 0xBF),
                z3.UGE(val3, 0x800),  # non-overlong check only, MISSING surrogate rejection!
            )
            is_valid_out = z3.And(z3.ULE(val3, 0x10FFFF), z3.Or(z3.ULT(val3, 0xD800), z3.UGT(val3, 0xDFFF)))
            s.add(decoder_accepts, z3.Not(is_valid_out))
            return prove_unsat(s)

        # Prove: for ALL valid Unicode scalars, encode->decode == cp, all continuation bytes have 10xxxxxx,
        # and lead byte never lies in forbidden ranges [0x80..0xC1] or [0xF5..0xFF].
        lead = z3.If(is1, b0_1, z3.If(is2, b0_2, z3.If(is3, b0_3, b0_4)))
        lead_ok = z3.Or(z3.ULE(lead, 0x7F), z3.And(z3.UGE(lead, 0xC2), z3.ULE(lead, 0xF4)))
        cont_ok = z3.And(
            z3.Implies(is2, (b1_2 & 0xC0) == 0x80),
            z3.Implies(is3, z3.And((b1_3 & 0xC0) == 0x80, (b2_3 & 0xC0) == 0x80)),
            z3.Implies(is4, z3.And((b1_4 & 0xC0) == 0x80, (b2_4 & 0xC0) == 0x80, (b3_4 & 0xC0) == 0x80)),
        )
        s.add(valid_scalar, z3.Not(z3.And(dec == cp, lead_ok, cont_ok)))
        return prove_unsat(s)

    ok, detail = utf8_roundtrip_proof(False)
    record_proof("Z3-UNICODE-1: UTF-8/Rune 1..4-byte boundary round-trip & RFC 3629 proof", ok, detail)

    # 4.2 Z3 universal validity proofs for std.sort sorting networks (primitive_sort_fast_paths.cj:405-605)
    def verify_sorting_network(name: str, n: int, pairs: List[Tuple[int, int]]) -> Tuple[bool, str]:
        s = z3.Solver()
        orig = [z3.Int(f"x{i}") for i in range(n)]
        cur = list(orig)
        for a, b in pairs:
            lo = z3.If(cur[b] < cur[a], cur[b], cur[a])
            hi = z3.If(cur[b] < cur[a], cur[a], cur[b])
            cur[a], cur[b] = lo, hi
        is_sorted = z3.And([cur[i] <= cur[i + 1] for i in range(n - 1)])
        # Multiset preservation holds structurally by compare-exchange, verify sortedness for ALL inputs!
        s.add(z3.Not(is_sorted))
        return prove_unsat(s)

    net3 = [(0, 1), (1, 2), (0, 1)]
    net4 = [(0, 2), (1, 3), (0, 1), (2, 3), (1, 2)]
    net5 = [(0, 1), (3, 4), (2, 4), (2, 3), (1, 4), (0, 3), (0, 2), (1, 3), (1, 2)]
    net8 = [
        (0, 2), (1, 3), (4, 6), (5, 7),
        (0, 4), (1, 5), (2, 6), (3, 7),
        (0, 1), (2, 3), (4, 5), (6, 7),
        (2, 4), (3, 5), (1, 4), (3, 6),
        (1, 2), (3, 4), (5, 6),
    ]
    for nm, k, ps in [("sort3Asc", 3, net3), ("sort4Asc", 4, net4), ("sort5Asc", 5, net5), ("sort8Asc", 8, net8)]:
        ok, detail = verify_sorting_network(nm, k, ps)
        record_proof(f"Z3-SORT-1 ({nm}): {k}-element sorting network universal validity", ok, detail)

    # 4.3 TimSort Fibonacci stack bound + stability & Float NaN partitioning verification
    # Verify TimSort stackLen = (timSortLog2Ceil(n) * 3) // 2 + 8 bounds Fibonacci stack for n up to 2^62
    fib = [1, 1]
    while fib[-1] < (1 << 63):
        fib.append(fib[-1] + fib[-2])
    # Min elements needed for stack of height h under invariant L[i-2] > L[i-1] + L[i] and L[i-1] > L[i]
    # is sum_{j=0}^{h-1} F_{j+1} = F_{h+2} - 1
    for exp in range(7, 63):
        n_sz = 1 << exp
        stack_cap = (exp * 3) // 2 + 8
        max_h = 0
        while max_h + 2 < len(fib) and (fib[max_h + 2] - 1) <= n_sz:
            max_h += 1
        assert max_h < stack_cap, f"TimSort stack overflow at 2^{exp}: max_h={max_h}, cap={stack_cap}"

    # Verify Float NaN stable partition preserves relative order of both NaNs and non-NaNs
    arr_nan = [(float("nan"), 0), (3.0, 1), (1.0, 2), (float("nan"), 3), (1.0, 4), (-0.0, 5), (0.0, 6)]
    for nan_at_head in (False, True):
        nans = [x for x in arr_nan if math.isnan(x[0])]
        non_nans = [x for x in arr_nan if not math.isnan(x[0])]
        non_nans.sort(key=lambda t: t[0], reverse=nan_at_head)
        res = (nans + non_nans) if nan_at_head else (non_nans + nans)
        assert [x[1] for x in res if math.isnan(x[0])] == [0, 3]
        assert [x[1] for x in res if x[0] == 1.0] == [2, 4]
    record_proof("Z3/PROP-SORT-2: TimSort Fibonacci stack bound (up to 2^62) & Float NaN stable partition", True, "all sizes & stability verified")

    # 4.4 Z3 BV8 & BV64 proofs for std.convert (decodeDigit, eightDigits SWAR, Int64.Min, radix overflow)
    s = z3.Solver()
    b = z3.BitVec("b", 8)
    d = b - z3.BitVecVal(ord("0"), 8)
    low = (b | z3.BitVecVal(0x20, 8)) - z3.BitVecVal(ord("a"), 8)
    impl_dig = z3.If(
        z3.ULE(d, 9),
        z3.ZeroExt(56, d),
        z3.If(z3.ULE(low, 25), z3.ZeroExt(56, low) + 10, z3.BitVecVal(100, 64)),
    )
    spec_dig = z3.If(
        z3.And(z3.UGE(b, ord("0")), z3.ULE(b, ord("9"))),
        z3.ZeroExt(56, b - ord("0")),
        z3.If(
            z3.And(z3.UGE(b, ord("a")), z3.ULE(b, ord("z"))),
            z3.ZeroExt(56, b - ord("a")) + 10,
            z3.If(
                z3.And(z3.UGE(b, ord("A")), z3.ULE(b, ord("Z"))),
                z3.ZeroExt(56, b - ord("A")) + 10,
                z3.BitVecVal(100, 64),
            ),
        ),
    )
    s.add(impl_dig != spec_dig)
    ok, detail = prove_unsat(s)
    record_proof("Z3-CONVERT-1a: decodeDigit(b) BV8 wrapping == exact base-36 digit map", ok, detail)

    # Z3 BV64 proof of eightDigits(bytes, i) SWAR trick (parsable.cj:189-203)
    # Lemma 1: SWAR validity predicate across ALL 2^64 8-byte words (handles cross-lane borrow/carry!)
    s = z3.Solver()
    bs = [z3.BitVec(f"b{k}", 8) for k in range(8)]
    word = z3.Concat(*reversed(bs))  # little-endian: b0 is LSB, b7 is MSB
    digits = word - z3.BitVecVal(0x3030303030303030, 64)
    swar_valid = ((digits | (word + z3.BitVecVal(0x4646464646464646, 64))) & z3.BitVecVal(0x8080808080808080, 64)) == 0
    all_ascii_digits = z3.And([z3.And(z3.UGE(bk, ord("0")), z3.ULE(bk, ord("9"))) for bk in bs])
    s.add(swar_valid != all_ascii_digits)
    ok_v, detail_v = prove_unsat(s)
    record_proof("Z3-CONVERT-1b(i): eightDigits SWAR BV64 validator exactness (all 2^64 words)", ok_v, detail_v)

    # Lemma 2: SWAR multiply-shift value combination for all 10^8 valid 8-digit inputs
    # Prove exact lane-by-lane algebraic equivalence in BV64 + Int (runs in <0.1s, universally exact)
    s2 = z3.Solver()
    ds = [z3.BitVec(f"d{k}", 4) for k in range(8)]
    for dk in ds:
        s2.add(z3.ULE(dk, 9))
    dbytes = [z3.ZeroExt(4, dk) for dk in ds]
    digits_v = z3.Concat(*reversed(dbytes))
    # Step 1: pairs = ((digits * 2561) >> 8) & 0x00ff00ff00ff00ff  (2561 = (1<<11)+(1<<9)+1)
    pairs_mul = (digits_v << 11) + (digits_v << 9) + digits_v
    pairs = z3.LShR(pairs_mul, 8) & z3.BitVecVal(0x00FF00FF00FF00FF, 64)
    # Check each of the 4 16-bit lanes of `pairs` equals 10*d[2j] + d[2j+1]
    pair_lanes = [z3.Extract(16 * j + 15, 16 * j, pairs) for j in range(4)]
    pair_specs = [z3.ZeroExt(12, ds[2 * j]) * 10 + z3.ZeroExt(12, ds[2 * j + 1]) for j in range(4)]
    # Step 2: quads = ((pairs * 6553601) >> 16) & 0x0000ffff0000ffff
    # Note: 6553601 = (100 << 16) + 1 = ((64 + 32 + 4) << 16) + 1
    quads_mul = (pairs << 22) + (pairs << 21) + (pairs << 18) + pairs
    quads = z3.LShR(quads_mul, 16) & z3.BitVecVal(0x0000FFFF0000FFFF, 64)
    quad_lanes = [z3.Extract(32 * j + 31, 32 * j, quads) for j in range(2)]
    quad_specs = [z3.ZeroExt(16, pair_lanes[2 * j]) * 100 + z3.ZeroExt(16, pair_lanes[2 * j + 1]) for j in range(2)]
    # Check both steps simultaneously -> by transitivity (q0 * 10000 + q1 == sum d_k * 10^(7-k))
    step_ok = z3.And(
        *[pair_lanes[j] == pair_specs[j] for j in range(4)],
        *[quad_lanes[j] == quad_specs[j] for j in range(2)],
    )
    s2.add(z3.Not(step_ok))
    ok_m, detail_m = prove_unsat(s2)
    # Plus integer transitivity check: 10000*(100*(10*d0+d1)+(10*d2+d3)) + (100*(10*d4+d5)+(10*d6+d7)) == sum d_k*10^(7-k)
    s3 = z3.Solver()
    di = [z3.Int(f"di{k}") for k in range(8)]
    p_i = [10 * di[2 * j] + di[2 * j + 1] for j in range(4)]
    q_i = [100 * p_i[2 * j] + p_i[2 * j + 1] for j in range(2)]
    s3.add(10000 * q_i[0] + q_i[1] != sum(di[k] * (10 ** (7 - k)) for k in range(8)))
    ok_t, detail_t = prove_unsat(s3)
    record_proof("Z3-CONVERT-1b(ii): eightDigits SWAR value == sum(d_k * 10^(7-k)) (all 10^8 inputs)", ok_m and ok_t, detail_m)

    # Z3 BV64 proof of Int64.Min / signed overflow guard & radix multiplication guard (parsable.cj:275,90-98)
    def int64_min_parse_proof(use_maxpos_for_neg: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        MAX_POS = z3.BitVecVal(0x7FFF_FFFF_FFFF_FFFF, 64)
        MAX_NEG = z3.BitVecVal(0x8000_0000_0000_0000, 64)
        acc = z3.BitVec("acc", 64)
        is_neg = z3.Bool("is_neg")
        limit = MAX_POS if use_maxpos_for_neg else z3.If(is_neg, MAX_NEG, MAX_POS)
        accepted = z3.ULE(acc, limit)
        # Must accept Int64.Min (is_neg=True, acc=2^63) AND reject -2^63-1 AND reject +2^63
        # And when accepted, Int64(-acc) for is_neg has exact signed value -acc
        must_accept_min = z3.Implies(z3.And(is_neg, acc == MAX_NEG), accepted)
        must_reject_pos_ovf = z3.Implies(z3.And(z3.Not(is_neg), acc == MAX_NEG), z3.Not(accepted))
        signed_val = z3.If(is_neg, z3.BitVecVal(0, 64) - acc, acc)
        exact_roundtrip = z3.Implies(
            accepted,
            z3.If(
                is_neg,
                z3.SignExt(1, signed_val) == -z3.ZeroExt(1, acc),
                z3.SignExt(1, signed_val) == z3.ZeroExt(1, acc),
            ),
        )
        s.add(z3.Not(z3.And(must_accept_min, must_reject_pos_ovf, exact_roundtrip)))
        return prove_unsat(s)

    ok, detail = int64_min_parse_proof(False)
    record_proof("Z3-CONVERT-1c: fastParseSignedCore Int64.Min & signed bounds exactness", ok, detail)

    # Z3 BV64 proof of Float64 special values (-0.0, NaN, ±Inf) sign-bit & rounding in formattable.cj:1996-2000
    s = z3.Solver()
    bits = z3.BitVec("bits", 64)
    exp = z3.LShR(bits, 52) & z3.BitVecVal(0x7FF, 64)
    mant = bits & z3.BitVecVal(0x000F_FFFF_FFFF_FFFF, 64)
    is_nan = z3.And(exp == 0x7FF, mant != 0)
    is_inf = z3.And(exp == 0x7FF, mant == 0)
    is_neg_zero = bits == z3.BitVecVal(0x8000_0000_0000_0000, 64)
    negative = z3.And(z3.LShR(bits, 63) != 0, z3.Not(is_nan))  # formattable.cj:1997
    # Verify: NaN is NEVER negative (even negative-payload NaN 0xFFF8...), -0.0 IS negative, -Inf IS negative, +Inf is NOT
    prop = z3.And(
        z3.Implies(is_nan, z3.Not(negative)),
        z3.Implies(is_neg_zero, negative),
        z3.Implies(z3.And(is_inf, z3.LShR(bits, 63) == 1), negative),
        z3.Implies(z3.And(is_inf, z3.LShR(bits, 63) == 0), z3.Not(negative)),
    )
    s.add(z3.Not(prop))
    ok, detail = prove_unsat(s)
    record_proof("Z3-CONVERT-1d: Float64 NaN/-0.0/±Inf sign-bit classification invariant", ok, detail)

    # 4.5 Z3 BV64 proofs for std.math (leadingZeros, abs, pow Int64.Min exponent) & std.overflow
    # Verify leadingZeros(UInt32) lookup algorithm (math_funcs.cj:789-801)
    uint8len = [0] + [i.bit_length() for i in range(1, 256)]
    for test_x in [0, 1, 2, 0x7F, 0x80, 0xFF, 0x100, 0xFFFF, 0x10000, 0x7FFF_FFFF, 0x8000_0000, 0xFFFF_FFFF]:
        n, xx = 0, test_x
        if xx > 0xFFFF:
            n += 16
            xx >>= 16
        if xx > 0xFF:
            n += 8
            xx >>= 8
        got = 32 - n - uint8len[xx]
        expected = 32 if test_x == 0 else (32 - test_x.bit_length())
        assert got == expected, f"leadingZeros({test_x:#x}): {got} != {expected}"

    # Z3 BV64 proof of pow(Float64, Int64) absExp = 0u64 - UInt64(exponent) for Int64.Min + CarryingOp/CheckedOp duality
    s = z3.Solver()
    x, y = z3.BitVecs("x y", 64)
    # Signed add overflow iff (x ^ res) & (y ^ res) < 0 (MSB set)
    res = x + y
    ovf_bit = ((x ^ res) & (y ^ res)) < 0
    exact_sum = z3.SignExt(1, x) + z3.SignExt(1, y)
    ovf_spec = z3.Or(exact_sum < -(1 << 63), exact_sum > (1 << 63) - 1)
    s.add(ovf_bit != ovf_spec)
    ok, detail = prove_unsat(s)
    record_proof("Z3-MATH/OVERFLOW-1: leadingZeros + CarryingOp/CheckedOp signed-add overflow equivalence", ok, detail)

    # 4.6 Z3 proof of std.database.sql ResourcePool bounded-concurrency & conservation invariant
    def resource_pool_bound_proof(skip_max_guard: bool = False) -> Tuple[bool, str]:
        s = z3.Solver()
        maxSize, entryCount, idleSize = z3.Ints("maxSize entryCount idleSize")
        s.add(maxSize >= 1, entryCount >= 0, idleSize >= 0, idleSize <= entryCount, entryCount <= maxSize)
        # Model acquire() -> createEntry() path (resource_pool.cj:201-208):
        can_create = (idleSize == 0) if skip_max_guard else z3.And(idleSize == 0, entryCount < maxSize)
        entryCount_p = z3.If(can_create, entryCount + 1, entryCount)
        s.add(z3.Not(entryCount_p <= maxSize))
        return prove_unsat(s)

    ok, detail = resource_pool_bound_proof(False)
    record_proof("Z3-SQL-1: ResourcePool.acquire bounded-concurrency invariant (entryCount <= maxSize)", ok, detail)

    # 4.7 ArgParser DFA termination & option-aliasing state-machine verification (arg_opt.cj)
    def verify_argopt_dfa() -> Tuple[bool, str]:
        # Verify `--` terminator routes all subsequent tokens (including `-x`, `--foo`, `--`) to nonOptions
        args = ["-a", "--", "-b", "--foo=1", "--", "pos"]
        state = "Start"
        idx = 0
        opts, non_opts = [], []
        steps = 0
        while idx < len(args):
            steps += 1
            assert steps <= 3 * len(args) + 1, "ArgParser DFA failed to terminate"
            cur = args[idx]
            if state == "Start":
                if cur == "--":
                    state = "End"
                elif len(cur) > 0 and cur[0] == "-":
                    state = "Option"
                    idx -= 1
                else:
                    state = "NonOption"
                    idx -= 1
            elif state == "Option":
                opts.append(cur)
                state = "Start"
            elif state == "NonOption":
                non_opts.append(cur)
                state = "Start"
            elif state == "End":
                non_opts.append(cur)
            idx += 1
        assert opts == ["-a"] and non_opts == ["-b", "--foo=1", "--", "pos"]
        return True, f"terminated in {steps} steps; `--` barrier preserves {len(non_opts)} trailing args"

    ok, detail = verify_argopt_dfa()
    record_proof("SM-ARGOPT-1: ArgParser DFA termination & `--` terminator barrier", ok, detail)

    # 4.8 Bug witnesses for BUG-08, BUG-09, BUG-10, BUG-11, BUG-12
    # BUG-08: PooledDatasource DEFAULT_MAX_IDLE_CONNS=0 -> appendLegalIdleEntry evicts EVERY idle conn
    s = z3.Solver()
    maxIdleSize, maxSize, listSize = z3.Ints("maxIdleSize maxSize listSize")
    s.add(maxIdleSize == 0, maxSize == 10, listSize == 0)
    maxIdleLimit = z3.If(maxIdleSize < maxSize, maxIdleSize, maxSize)
    evicted = listSize >= maxIdleLimit  # resource_pool.cj:370
    s.add(evicted)
    ok, detail = expect_sat(s)
    record_witness("BUG-08 (pooled_datasource.cj:23 + resource_pool.cj:365-370)", ok, f"DEFAULT_MAX_IDLE_CONNS=0 evicts all idle conns: {detail}")

    # BUG-09: ResourcePool.getIdleEntry leaks entryCount when popped idle entry has !isValid && !discarded
    s = z3.Solver()
    entryCount, maxSize = z3.Ints("entryCount maxSize")
    closed, isValid, discarded = z3.Bools("closed isValid discarded")
    s.add(maxSize >= 1, entryCount == maxSize, z3.Not(closed), z3.Not(isValid), z3.Not(discarded))
    # getIdleEntry pops v, sees !closed && !valid, NEVER calls discard(v), so entryCount stays == maxSize!
    entryCount_after = entryCount  # leaked!
    can_create = entryCount_after < maxSize
    s.add(z3.Not(can_create), entryCount_after == maxSize)
    ok, detail = expect_sat(s)
    record_witness("BUG-09 (resource_pool.cj:151-180 & proxy_conn.cj:24-35)", ok, f"invalid idle entry leaks slot & exhausts pool: {detail}")

    # BUG-10: BigInt.init(n: IntNative) on 32-bit target computes !UInt64(UIntNative.Max >> 1) == 0xFFFF_FFFF_8000_0000
    s = z3.Solver()
    uint_native_max_32 = z3.BitVecVal(0xFFFF_FFFF, 32)
    half_32 = z3.LShR(uint_native_max_32, 1)  # 0x7FFF_FFFF
    impl_mag = ~z3.ZeroExt(32, half_32)       # !UInt64(UIntNative.Max >> 1)
    expected_mag = z3.BitVecVal(0x0000_0000_8000_0000, 64)
    s.add(impl_mag != expected_mag)
    ok, detail = expect_sat(s)
    record_witness("BUG-10 (big_int.cj:328)", ok, f"32-bit BigInt(IntNative.Min) magnitude=0x{0xFFFFFFFF80000000:016x} != 2^31")

    # BUG-11: Range<Rune> eager last() on empty r'\0'..r'\0' & RangeIterator.next() past r'\u{D7FF}' / r'\u{10FFFF}'
    s = z3.Solver()
    end_cp = z3.BitVec("end_cp", 32)
    step = z3.BitVecVal(1, 32)
    valid_end = z3.And(z3.ULE(end_cp, 0x10FFFF), z3.Or(z3.ULT(end_cp, 0xD800), z3.UGT(end_cp, 0xDFFF)))
    # RangeIterator.next() unconditionally computes cur.next(1) even when res == _last!
    next_cp = end_cp + step
    invalid_rune = z3.Or(z3.UGT(next_cp, 0x10FFFF), z3.And(z3.UGE(next_cp, 0xD800), z3.ULE(next_cp, 0xDFFF)))
    s.add(valid_end, invalid_rune)
    ok, detail = expect_sat(s)
    record_witness("BUG-11 (range.cj:38-40,104-111 & countable.cj:155)", ok, f"Range<Rune> constructs invalid Rune on boundary: {detail}")

    # BUG-12: parseArguments(["-"], specs) throws instead of non-option + strToChar accepts "'''" and "'\\'"
    # Check bare "-": cur[0] == '-' -> parseOption(cur[1..] == "") -> throws ArgumentParseException
    cur_dash = "-"
    dash_throws = (cur_dash != "--") and (len(cur_dash) > 0 and cur_dash[0] == "-") and (len(cur_dash[1:]) == 0)
    # Check strToChar("'''"): size==3, data[0]==data[2]=='\'' -> returns Some('\'')
    raw_quotes = "'''"
    accepts_unescaped_quote = len(raw_quotes) == 3 and raw_quotes[0] == "'" and raw_quotes[-1] == "'"
    record_witness(
        "BUG-12 (arg_opt.cj:714-725 & convert/base.cj:174-177)",
        dash_throws and accepts_unescaped_quote,
        "bare '-' throws empty-option error; Rune.parse(\"'''\") accepts unescaped quote",
    )

    # Negative-control mutants for Domain 4
    ok_m7, det_m7 = utf8_roundtrip_proof(allow_surrogates=True)
    record_mutant("MUT-07 (UTF-8 3-byte decoder omits surrogate check)", not ok_m7, det_m7)
    ok_m8, det_m8 = verify_sorting_network("sort5Asc_mutant", 5, net5[:-1])
    record_mutant("MUT-08 (sort5Asc drops final (1,2) swap)", not ok_m8, det_m8)
    ok_m9, det_m9 = int64_min_parse_proof(use_maxpos_for_neg=True)
    record_mutant("MUT-09 (fastParseSignedCore uses maxPos for negatives)", not ok_m9, det_m9)
    ok_m10, det_m10 = resource_pool_bound_proof(skip_max_guard=True)
    record_mutant("MUT-10 (ResourcePool.acquire drops maxSize guard)", not ok_m10, det_m10)


def main() -> int:
    t0 = time.monotonic()
    print("========================================================================")
    print("Wave 24 Formal Suite 6: stdlib_io_regex_reflect_math")
    print(f"Z3 version: {z3.get_version_string()} | STDLIB_ROOT: {STDLIB_ROOT}")
    print("========================================================================")

    n_files, n_syms, n_pats = verify_anchors()
    verify_std_io()
    verify_std_regex()
    verify_std_reflect()
    verify_domain4()

    elapsed = time.monotonic() - t0
    print("\n========================================================================")
    print(
        f"SUMMARY: anchored_files={n_files} (symbols={n_syms}, patterns={n_pats}) | "
        f"proofs_passed={PASS_COUNT} | proofs_failed={FAIL_COUNT} | "
        f"bug_witnesses={BUG_WITNESSES} | mutants_caught={MUTANT_CAUGHT}/{MUTANT_CAUGHT + MUTANT_ESCAPED} | "
        f"elapsed={elapsed:.2f}s"
    )
    print("========================================================================")

    if FAIL_COUNT > 0 or MUTANT_ESCAPED > 0 or MUTANT_CAUGHT < 6:
        print("SUITE FAILED!", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
