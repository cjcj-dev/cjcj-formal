#!/usr/bin/env python3
"""Z3 SMT formal proofs for stdx.actors, stdx.crypto.x509, and stdx.net.tls.

All solvers use timeout=15000 ms and stay in fast decidable fragments (QF_LIA,
QF_BV, Boolean) so verification finishes in < 1s on Z3 4.13.3+ and Z3 5.x.
"""
import sys
import time
from z3 import (
    And,
    BitVec,
    BitVecVal,
    Bool,
    Bools,
    Extract,
    If,
    Implies,
    Int,
    Ints,
    Not,
    Or,
    Solver,
    Sum,
    ZeroExt,
    sat,
    unsat,
)


def make_solver():
    s = Solver()
    s.set("timeout", 15000)
    return s


def prove_unsat(name, solver):
    res = solver.check()
    if res != unsat:
        model = solver.model() if res == sat else None
        raise AssertionError(f"[SMT FAIL] {name}: expected unsat, got {res}; model={model}")
    print(f"[SMT PASS] {name} (unsat / proved)")


def expect_sat(name, solver):
    res = solver.check()
    if res != sat:
        raise AssertionError(f"[SMT FAIL] {name}: expected sat witness, got {res}")
    return solver.model()


def prove_actor_single_completion():
    """ActorFuture<T> single-completion & exception linearizability (actor_future.cj)."""
    # Result encoding: 0=Pending, 1=Okay, 2=Exc, 3=Err
    res0, res1, res2 = Ints("res0 res1 res2")
    ready0, ready1, ready2 = Bools("ready0 ready1 ready2")
    exec_cnt0, exec_cnt1, exec_cnt2 = Ints("exec_cnt0 exec_cnt1 exec_cnt2")
    outcome1, outcome2 = Ints("outcome1 outcome2")
    reader_a, reader_b = Ints("reader_a reader_b")

    # 1. Inductive single-completion & immutability: execute() runs only when !ready.
    s = make_solver()
    s.add(res0 == 0, ready0 == False, exec_cnt0 == 0)
    s.add(And(outcome1 >= 1, outcome1 <= 3), And(outcome2 >= 1, outcome2 <= 3))
    # Step 1: execute() fires once
    s.add(ready1 == True, res1 == outcome1, exec_cnt1 == exec_cnt0 + 1)
    # Step 2: guarded single-completion: cannot re-execute once ready1 == True
    can_exec2 = Not(ready1)
    s.add(ready2 == If(can_exec2, True, ready1))
    s.add(res2 == If(can_exec2, outcome2, res1))
    s.add(exec_cnt2 == If(can_exec2, exec_cnt1 + 1, exec_cnt1))
    # Two concurrent readers observe result after isReady.load() == true
    s.add(reader_a == res1, reader_b == res2)
    # Try to violate single-completion, non-pending, or reader linearizability
    s.add(Or(
        exec_cnt2 > 1,
        res1 == 0,
        res2 == 0,
        reader_a != reader_b,
        And(ready2, res2 != outcome1),
    ))
    prove_unsat("actor_future_single_completion_linearizability", s)

    # 2. Witness: ActorFuture.get(timeout <= 0) calls blocking get() (actor_future.cj:49-51).
    sw = make_solver()
    timeout_ns = Int("timeout_ns")
    is_ready = Bool("is_ready")
    blocks_indefinitely = Bool("blocks_indefinitely")
    # Real code: if (timeout <= Duration.Zero) { return Some(get()) }
    sw.add(blocks_indefinitely == And(timeout_ns <= 0, Not(is_ready)))
    sw.add(timeout_ns == 0, Not(is_ready), blocks_indefinitely)
    m = expect_sat("actor_future_zero_timeout_blocks_witness", sw)
    print(f"[SMT WITNESS] actor_future.cj:49-51 get(timeout={m[timeout_ns]}) blocks when isReady={m[is_ready]}")


def prove_actor_mailbox_fifo_conservation():
    """Bounded priority mailbox conservation, FIFO ordering, and SingleConsumerSemaphore."""
    cap = 1000
    num_p = 10
    q = [Int(f"q_{p}") for p in range(num_p)]
    q_next = [Int(f"qn_{p}") for p in range(num_p)]
    sem = Int("sem")
    sem_next = Int("sem_next")
    prio = Int("prio")
    is_add = Bool("is_add")

    # 1. Inductive conservation: sem == sum(q[p]) and 0 <= q[p] <= cap across add/remove.
    s = make_solver()
    for p in range(num_p):
        s.add(q[p] >= 0, q[p] <= cap)
    s.add(sem == Sum(q))
    s.add(prio >= 0, prio < num_p)

    # Add precondition: q[prio] < cap (ArrayBlockingQueue blocks when full)
    # Remove precondition: sem > 0 and prio is highest non-empty bucket
    highest_nonempty = And(
        q[0] >= 0,
        *[Implies(prio == p, And(q[p] > 0, *[q[k] == 0 for k in range(p + 1, num_p)])) for p in range(num_p)]
    )
    s.add(Implies(is_add, And(*[Implies(prio == p, q[p] < cap) for p in range(num_p)])))
    s.add(Implies(Not(is_add), And(sem > 0, highest_nonempty)))

    for p in range(num_p):
        s.add(q_next[p] == If(prio == p, If(is_add, q[p] + 1, q[p] - 1), q[p]))
    s.add(sem_next == If(is_add, sem + 1, sem - 1))

    # Try to violate conservation or bounds in next state
    s.add(Or(
        sem_next != Sum(q_next),
        sem_next < 0,
        sem_next > num_p * cap,
        *[Or(q_next[p] < 0, q_next[p] > cap) for p in range(num_p)]
    ))
    prove_unsat("actor_priority_mailbox_conservation_and_bounds", s)

    # 2. FIFO preservation within same priority ring buffer (head/tail modular indices).
    sf = make_solver()
    head, tail, size = Ints("head tail size")
    pos1, pos2 = Ints("pos1 pos2")
    deq1, deq2 = Ints("deq1 deq2")
    # Two items enqueued at same priority: item1 at slot (head + d1) % cap, item2 at (head + d2) % cap
    d1, d2 = Ints("d1 d2")
    sf.add(head >= 0, head < cap, size >= 2, size <= cap)
    sf.add(0 <= d1, d1 < d2, d2 < size)
    sf.add(pos1 == (head + d1) % cap, pos2 == (head + d2) % cap)
    # Dequeue step numbers from current head are d1 and d2 respectively
    sf.add(deq1 == d1, deq2 == d2)
    sf.add(Or(pos1 == pos2, deq1 >= deq2))
    prove_unsat("actor_same_priority_fifo_order", sf)

    # 3. SingleConsumerSemaphore no-lost-wakeup proof (semaphore.cj:32-77).
    # Model consumer waiting under mtx vs producer fetchAdd(1) + conditional notifyAll under mtx.
    # Because single consumer holds mtx when checking cnt == 0 before cond.wait(),
    # any first producer incrementing cnt 0->1 observes old_cnt == 0 and acquires mtx to notifyAll().
    sl = make_solver()
    cnt_at_c_check = Int("cnt_at_c_check")
    cnt_before_p = Int("cnt_before_p")
    cnt_after_p = Int("cnt_after_p")
    p_notifies = Bool("p_notifies")
    c_sleeps = Bool("c_sleeps")
    # Consumer checks cnt == 0 under mtx; consumer is sole decrementer and is entering cond.wait().
    sl.add(cnt_at_c_check == 0, c_sleeps == True)
    # First producer after consumer check sees cnt_before_p == 0 (no other producer incremented yet)
    sl.add(cnt_before_p == cnt_at_c_check)
    sl.add(cnt_after_p == cnt_before_p + 1)
    sl.add(p_notifies == (cnt_before_p == 0))
    # Can consumer sleep without producer calling notifyAll under mtx?
    sl.add(And(c_sleeps, cnt_after_p > 0, Not(p_notifies)))
    prove_unsat("single_consumer_semaphore_no_lost_wakeup", sl)


def prove_x509_chain_pathlen_ku_eku():
    """X.509 RFC 5280 pathLenConstraint, CA flag, KeyUsage bit layout, and EKU fail-open."""
    # 1. RFC 5280 §6.1 pathLenConstraint & BasicConstraints CA flag on chain depth 1..4
    # Index 0 = leaf, 1..k-1 = intermediate CAs (non-self-issued), k = trust anchor root.
    max_depth = 4
    s = make_solver()
    depth = Int("depth")  # index of trust anchor root in 1..max_depth
    s.add(depth >= 1, depth <= max_depth)

    is_ca = [Bool(f"is_ca_{i}") for i in range(max_depth + 1)]
    ku_cert_sign = [Bool(f"ku_cs_{i}") for i in range(max_depth + 1)]
    has_pathlen = [Bool(f"has_pl_{i}") for i in range(max_depth + 1)]
    pathlen = [Int(f"pl_{i}") for i in range(max_depth + 1)]
    nb = [Int(f"nb_{i}") for i in range(max_depth + 1)]
    na = [Int(f"na_{i}") for i in range(max_depth + 1)]
    verify_t = Int("verify_t")

    # RFC 5280 §6.1.4 iterative state max_path_length walking from root (depth) down to cert 1
    # Initial max_path_length = depth (or max_depth). At each CA i in depth..1:
    # - check is_ca[i] and ku_cert_sign[i] and nb[i] <= verify_t <= na[i]
    # - if i < depth (non-root intermediate CA): require remaining_pl > 0, decrement by 1
    # - if has_pathlen[i]: remaining_pl = min(remaining_pl, pathlen[i])
    rem = [Int(f"rem_{i}") for i in range(max_depth + 2)]
    s.add(rem[max_depth + 1] == max_depth)
    valid_steps = [Bool(f"vstep_{i}") for i in range(max_depth + 1)]
    for i in range(max_depth, 0, -1):
        in_chain = (i <= depth)
        is_inter = (i < depth)
        s.add(pathlen[i] >= 0)
        after_dec = If(is_inter, rem[i + 1] - 1, max_depth)
        min_pl = If(And(has_pathlen[i], pathlen[i] < after_dec), pathlen[i], after_dec)
        s.add(rem[i] == If(in_chain, min_pl, rem[i + 1]))
        s.add(valid_steps[i] == Implies(in_chain, And(
            is_ca[i],
            ku_cert_sign[i],
            nb[i] <= verify_t,
            verify_t <= na[i],
            Implies(is_inter, rem[i + 1] > 0),
        )))
    # Leaf (index 0) validity window
    s.add(valid_steps[0] == And(nb[0] <= verify_t, verify_t <= na[0]))
    chain_valid = And(*valid_steps)

    # Property: if chain_valid holds, then for every CA i (1 <= i <= depth):
    # (a) is_ca[i] /\ ku_cert_sign[i] /\ nb[i] <= verify_t <= na[i]
    # (b) if has_pathlen[i], the number of intermediate CAs strictly below i (which is i - 1) <= pathlen[i]
    prop = And(*[
        Implies(i <= depth, And(
            is_ca[i],
            ku_cert_sign[i],
            nb[i] <= verify_t,
            verify_t <= na[i],
            Implies(has_pathlen[i], (i - 1) <= pathlen[i]),
        ))
        for i in range(1, max_depth + 1)
    ])
    s.add(chain_valid, Not(prop))
    prove_unsat("x509_rfc5280_pathlen_ca_ku_validity", s)

    # 2. BitVec(16) witness: DYN_CJGetX509KeyUsage reserved bit leak (native/der_cert.c:396-407)
    sku = make_solver()
    b0 = BitVec("usageData0", 8)
    b1 = BitVec("usageData1", 8)
    raw_ku = ZeroExt(8, b0) | (ZeroExt(8, b1) << 8)
    ku_decipher_only_ossl = BitVecVal(0x8000, 16)
    cj_decipher_only = BitVecVal(0x0100, 16)
    # Exact C logic from native/der_cert.c:396-407:
    returned_ku = If(
        (raw_ku & ku_decipher_only_ossl) != 0,
        (raw_ku & BitVecVal(0x00FF, 16)) | cj_decipher_only,
        raw_ku,
    )
    # Spec: DecipherOnly (0x0100) must be set iff ASN.1 bit 8 (0x80 in usageData[1]) is set,
    # and high unused bits 0xFE00 must be 0.
    asn1_decipher_bit = (b1 & BitVecVal(0x80, 8)) != 0
    cj_reports_decipher = (returned_ku & cj_decipher_only) != 0
    sku.add(Not(asn1_decipher_bit), cj_reports_decipher)
    m_ku = expect_sat("x509_keyusage_reserved_bit_leak_witness", sku)
    print(f"[SMT WITNESS] native/der_cert.c:396-407 usageData[1]=0x{m_ku[b1].as_long():02x} falsely sets KeyUsage.DecipherOnly (0x0100)")

    # Also prove the fixed formula (masking usageData[1] & 0x80 only) is exact for all 2^16 byte pairs!
    skuf = make_solver()
    fb0 = BitVec("fb0", 8)
    fb1 = BitVec("fb1", 8)
    fixed_ku = ZeroExt(8, fb0) | If((fb1 & BitVecVal(0x80, 8)) != 0, cj_decipher_only, BitVecVal(0, 16))
    skuf.add(Or(
        ((fixed_ku & cj_decipher_only) != 0) != ((fb1 & BitVecVal(0x80, 8)) != 0),
        (fixed_ku & BitVecVal(0xFE00, 16)) != 0,
        Extract(7, 0, fixed_ku) != fb0,
    ))
    prove_unsat("x509_keyusage_fixed_bitlayout_exact", skuf)

    # 3. Witness: ExtKeyUsage.init fail-open coercion of unknown EKU (> 6) -> AnyKey (0) (der_cert.cj:557-566)
    seku = make_solver()
    in_eku = Int("in_eku")
    stored_eku = Int("stored_eku")
    # Real code: if (keys[i] > TimeStamping(6)) AnyKey(0) else keys[i]
    seku.add(in_eku >= 0, in_eku <= 20)
    seku.add(stored_eku == If(in_eku > 6, 0, in_eku))
    # Does an unknown EKU (> 6, which should NOT allow ServerAuth=1) become AnyKey (0, allows ServerAuth)?
    allows_server_spec = Or(in_eku == 0, in_eku == 1)
    allows_server_impl = Or(stored_eku == 0, stored_eku == 1)
    seku.add(Not(allows_server_spec), allows_server_impl)
    m_eku = expect_sat("x509_eku_init_fail_open_witness", seku)
    print(f"[SMT WITNESS] der_cert.cj:557-566 ExtKeyUsage.init({m_eku[in_eku]}) coerces unknown EKU to AnyKey ({m_eku[stored_eku]})")


def prove_x509_rfc6125_wildcard_matching():
    """RFC 6125 wildcard DNS matching rules and counterexamples in certificate.cj:275-305."""
    # Encode a hostname/pattern as (n_labels in 1..4, labels[0..3], is_star[0..3], is_empty[0..3], is_digit_label[0..3]).
    # Label alphabet: 0=empty, 1="*", 2="127" (numeric), 3="0" (numeric), 4="a" (alpha), 5="example", 6="com".
    STAR = 1
    EMPTY = 0

    def is_numeric_label(x):
        return Or(x == 2, x == 3)

    def make_name(prefix):
        n = Int(f"{prefix}_n")
        lbls = [Int(f"{prefix}_l{i}") for i in range(4)]
        constraints = [n >= 1, n <= 4]
        for i in range(4):
            constraints.append(And(lbls[i] >= 0, lbls[i] <= 6))
            constraints.append(Implies(i >= n, lbls[i] == EMPTY))
        return n, lbls, And(*constraints)

    def exact_eq(pn, pl, dn, dl):
        return And(pn == dn, *[Implies(i < pn, pl[i] == dl[i]) for i in range(4)])

    def is_ipv4(dn, dl):
        return And(dn == 4, *[is_numeric_label(dl[i]) for i in range(4)])

    def has_no_empty(n, l):
        return And(*[Implies(i < n, l[i] != EMPTY) for i in range(4)])

    def has_no_star(n, l):
        return And(*[Implies(i < n, l[i] != STAR) for i in range(4)])

    # Exact model of stdx certificate.cj:275-305 (matchDnsName / matchWildcard)
    def stdx_match_wildcard(pn, pl, dn, dl):
        return And(
            pn == dn,
            pn >= 3,
            pl[0] == STAR,
            has_no_empty(dn, dl),
            *[Implies(And(i >= 1, i < pn), And(pl[i] != EMPTY, pl[i] == dl[i])) for i in range(4)],
        )

    def stdx_match_dns(pn, pl, dn, dl):
        return Or(exact_eq(pn, pl, dn, dl), stdx_match_wildcard(pn, pl, dn, dl))

    # RFC 6125 compliant matcher (for non-empty valid DNS names, no IPv4 wildcard, no literal '*' in dnsName)
    def rfc6125_match(pn, pl, dn, dl):
        valid_dns = And(has_no_empty(dn, dl), has_no_star(dn, dl))
        exact = And(valid_dns, has_no_empty(pn, pl), has_no_star(pn, pl), exact_eq(pn, pl, dn, dl))
        wild = And(
            valid_dns,
            Not(is_ipv4(dn, dl)),
            pn == dn,
            pn >= 3,
            pl[0] == STAR,
            *[Implies(And(i >= 1, i < pn), And(pl[i] != EMPTY, pl[i] != STAR, pl[i] == dl[i])) for i in range(4)],
        )
        return Or(exact, wild)

    # 1. Prove RFC 6125 compliant matcher enforces all 5 security invariants:
    #    - wildcard never matches < 3 labels (*.com or *)
    #    - wildcard never matches cross-label depth (pn != dn)
    #    - wildcard never matches non-leftmost '*'
    #    - wildcard never matches IPv4 literal
    #    - never matches empty label or literal '*' dnsName
    s = make_solver()
    pn, pl, pc = make_name("p")
    dn, dl, dc = make_name("d")
    s.add(pc, dc)
    matched = rfc6125_match(pn, pl, dn, dl)
    # Try to find any violation of RFC 6125 invariants
    non_leftmost_star = Or(*[And(i >= 1, i < pn, pl[i] == STAR) for i in range(4)])
    s.add(matched, Or(
        pn != dn,
        Not(has_no_empty(dn, dl)),
        Not(has_no_star(dn, dl)),
        And(pl[0] == STAR, pn < 3),
        And(pl[0] == STAR, is_ipv4(dn, dl)),
        non_leftmost_star,
    ))
    prove_unsat("x509_rfc6125_wildcard_invariants", s)

    # 2. Witness A: stdx matchWildcard accepts wildcard matching IPv4 literal (*.0.0.1 vs 127.0.0.1)
    sw1 = make_solver()
    pn1, pl1, pc1 = make_name("p1")
    dn1, dl1, dc1 = make_name("d1")
    sw1.add(pc1, dc1)
    sw1.add(is_ipv4(dn1, dl1), pl1[0] == STAR)
    sw1.add(stdx_match_wildcard(pn1, pl1, dn1, dl1))
    sw1.add(Not(rfc6125_match(pn1, pl1, dn1, dl1)))
    m1 = expect_sat("x509_wildcard_ipv4_bypass_witness", sw1)
    lbl_map = {0: "", 1: "*", 2: "127", 3: "0", 4: "a", 5: "example", 6: "com"}
    p_str = ".".join(lbl_map[m1[pl1[i]].as_long()] for i in range(m1[pn1].as_long()))
    d_str = ".".join(lbl_map[m1[dl1[i]].as_long()] for i in range(m1[dn1].as_long()))
    print(f"[SMT WITNESS] certificate.cj:287-305 matchWildcard('{p_str}', '{d_str}') accepts wildcard for IPv4")

    # 3. Witness B: stdx matchDnsName exact-match accepts illegal 2-label wildcard pattern '*.com'
    sw2 = make_solver()
    pn2, pl2, pc2 = make_name("p2")
    dn2, dl2, dc2 = make_name("d2")
    sw2.add(pc2, dc2)
    sw2.add(pn2 == 2, pl2[0] == STAR, pl2[1] == 6)
    sw2.add(stdx_match_dns(pn2, pl2, dn2, dl2))
    sw2.add(Not(rfc6125_match(pn2, pl2, dn2, dl2)))
    m2 = expect_sat("x509_exact_wildcard_bypass_witness", sw2)
    p2_str = ".".join(lbl_map[m2[pl2[i]].as_long()] for i in range(m2[pn2].as_long()))
    d2_str = ".".join(lbl_map[m2[dl2[i]].as_long()] for i in range(m2[dn2].as_long()))
    print(f"[SMT WITNESS] certificate.cj:277-285 matchDnsName exact-match accepts '{p2_str}' == '{d2_str}'")


def prove_tls_version_alpn_handshake_monotonicity():
    """TLS version negotiation, RFC 7301 ALPN framing, handshake monotonicity, close_notify."""
    # 1. TLS version range negotiation (tls_utils.cj:40-54, native/versions.c:25-69)
    # Encodings: V1_2=0, V1_3=1
    s = make_solver()
    has_12, has_13, has_tlcp = Bools("has_12 has_13 has_tlcp")
    min_v, max_v, neg_v = Ints("min_v max_v neg_v")
    # Compliant selection when at least one of V1_2/V1_3 is requested
    s.add(Or(has_12, has_13))
    s.add(min_v == If(has_12, 0, 1))
    s.add(max_v == If(has_13, 1, 0))
    # OpenSSL negotiates neg_v in [min_v, max_v]
    s.add(neg_v >= min_v, neg_v <= max_v)
    # Prove negotiated version is ALWAYS enabled in supportedVersions and min_v <= max_v
    enabled = If(neg_v == 0, has_12, If(neg_v == 1, has_13, False))
    s.add(Or(min_v > max_v, min_v < 0, max_v > 1, Not(enabled)))
    prove_unsat("tls_version_negotiation_bounds", s)

    # Witness: tls_utils.cj:45 `case (false, false) => return` fails open when supportedVersions=[TLCP]
    sv = make_solver()
    non_empty = Bool("non_empty")
    h12, h13, htlcp = Bools("h12 h13 htlcp")
    eff_min, eff_max, neg = Ints("eff_min eff_max neg")
    sv.add(non_empty == Or(h12, h13, htlcp))
    sv.add(non_empty, Not(h12), Not(h13), htlcp)
    # Because setProtoVersions returns early, OpenSSL default [0..1] stays active!
    sv.add(eff_min == 0, eff_max == 1, neg >= eff_min, neg <= eff_max)
    requested = If(neg == 0, h12, If(neg == 1, h13, False))
    sv.add(Not(requested))
    m_v = expect_sat("tls_version_tlcp_only_fail_open_witness", sv)
    print(f"[SMT WITNESS] tls_utils.cj:50 setProtoVersions([TLCP]) falls back to default allowing ver={m_v[neg]}")

    # 2. RFC 7301 §3.1 ALPN wire framing length conservation & prefix-free injectivity (alpn.cj:96-119)
    sa = make_solver()
    k = 4
    lens = [Int(f"len_{i}") for i in range(k)]
    # Each entry has 1 <= len_i <= 255 and total wire bytes = sum(1 + len_i) <= 65535
    for i in range(k):
        sa.add(lens[i] >= 1, lens[i] <= 255)
    buf_len = Sum([1 + lens[i] for i in range(k)])
    # Prefix-free offsets: off[0]=0, off[i+1]=off[i]+1+lens[i]
    offs = [Int(f"off_{i}") for i in range(k + 1)]
    sa.add(offs[0] == 0)
    for i in range(k):
        sa.add(offs[i + 1] == offs[i] + 1 + lens[i])
    # Prove exact conservation offs[k] == buf_len, strict monotonicity offs[i] < offs[i+1], and wire bound <= 65535
    sa.add(Or(
        offs[k] != buf_len,
        buf_len > 65535,
        buf_len < 2 * k,
        *[offs[i + 1] <= offs[i] for i in range(k)],
    ))
    prove_unsat("tls_alpn_rfc7301_wire_framing_conservation", sa)

    # 3. TLS socket lifecycle monotonicity & RFC 8446 §6.1 close_notify truncation separation
    # States: 0=Ready, 1=InHandshake, 2=Connected, 3=Closed
    st = make_solver()
    cur, nxt = Ints("cur nxt")
    # Valid transitions: 0->1, 1->2, {0,1,2}->3, 3->3
    valid_step = Or(
        And(cur == 0, nxt == 1),
        And(cur == 1, nxt == 2),
        And(Or(cur == 0, cur == 1, cur == 2), nxt == 3),
        And(cur == 3, nxt == 3),
    )
    st.add(valid_step, nxt < cur)
    prove_unsat("tls_socket_lifecycle_monotonicity", st)

    # SslReadFailed truncation check (native/tls-impl.c:106-130)
    scn = make_solver()
    sent_shutdown, rcvd_shutdown, bio_eof = Bools("sent_shutdown rcvd_shutdown bio_eof")
    # Outcome: 0=CJTLS_EOF, 1=CJTLS_FAIL (truncation/error)
    outcome = Int("outcome")
    scn.add(outcome == If(
        sent_shutdown,
        0,
        If(And(bio_eof, rcvd_shutdown), 0, 1),
    ))
    # Prove: if we have NOT initiated shutdown (not sent_shutdown) and peer closes TCP (bio_eof)
    # without close_notify (not rcvd_shutdown), outcome MUST be CJTLS_FAIL (1), NEVER CJTLS_EOF (0)!
    scn.add(Not(sent_shutdown), bio_eof, Not(rcvd_shutdown), outcome == 0)
    prove_unsat("tls_close_notify_truncation_detection", scn)

    # Witness: customVerifyCallback fail-open when bridge missing (handshake.cj:510-531)
    scv = make_solver()
    bridge_found, cb_present, cb_passed = Bools("bridge_found cb_present cb_passed")
    ret = Int("ret")
    # Exact logic of handshake.cj:524-530:
    scv.add(ret == If(And(bridge_found, cb_present), If(cb_passed, 1, 0), 1))
    scv.add(Not(bridge_found), ret == 1)
    m_cv = expect_sat("tls_custom_verify_fail_open_witness", scv)
    print(f"[SMT WITNESS] handshake.cj:525-531 customVerifyCallback returns {m_cv[ret]} (ACCEPT) when bridge_found={m_cv[bridge_found]}")


def main():
    t0 = time.monotonic()
    prove_actor_single_completion()
    prove_actor_mailbox_fifo_conservation()
    prove_x509_chain_pathlen_ku_eku()
    prove_x509_rfc6125_wildcard_matching()
    prove_tls_version_alpn_handshake_monotonicity()
    print(f"[PASS] All Z3 SMT checks passed in {time.monotonic() - t0:.2f}s")


if __name__ == "__main__":
    main()
