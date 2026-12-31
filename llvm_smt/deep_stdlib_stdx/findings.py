"""Defect witnesses: SAT here means the production guard admits (or rejects) the stated concrete input."""
from z3 import And, BitVecs, Bool, Int, Ints, Not, ULT, UGT
from vc import E, body, grab, whole


def tz_hours():
    b = body("std_time_parse_tzoffset")
    h = Int("hours")
    return [E(grab(b, r"if \((hours < 0 \|\| hours > \d+)\)"), {"hours": h}), h == 50], "Asia/Gaza footer 'EET-2EEST,M3.4.4/50,M10.4.4/50'"


def tz_negative():
    f = whole("std_time_parse_tzoffset")
    o = Int("offset")
    grab(f, r"catch \(_: Exception\) \{ (None) \}")
    return [E(grab(f, r"parseTZOffset\(restValue\[1\.\.\]\) if \((offset < 0)\) \{ throw"), {"offset": o}), o == -3600], \
        "America/Nuuk footer '<-02>2<-01>,M3.5.0/-1,M10.5.0/0'"


def ecdsa_leak():
    b = body("stdx_tls_ecdsa_sign")
    tail = b[b.index("if (!StdXCopyBytes("):]
    tail = tail[tail.index("return 0; }") + 11:]
    s = Bool("siglen_nonnull")
    guarded = E(grab(tail, r"if \((siglen)\) \{ free\(out\);"), {"__c__": 1, "siglen": s})
    if tail.count("free(out)") != 1:
        raise LookupError("free(out) moved")
    return [Not(guarded)], "success return with out still owned"


def ecdsa_zero_capacity():
    b = body("stdx_tls_ecdsa_sign")
    cap, eff, need, got = BitVecs("caller_capacity effective max_need got", 64)
    env = {"sigsize": cap, "max_need": need}
    z = E(grab(b, r"if \((sigsize == 0)\) \{ sigsize = max_need"), env)
    big = E(grab(b, r"if \((\(uint64_t\)got > sigsize)\)"), {"got": got, "sigsize": eff}, True)
    return [cap == 0, z, eff == need, need == 72, got > 0, Not(big), UGT(got, cap)], "non-NULL sig with *siglen == 0"


def ac_ref_leak():
    d, e = body("stdx_tls_ac_decrypt_init"), body("stdx_tls_ac_encrypt_init")
    rc0, rc1, old = Ints("old_refs_before old_refs_after old_key")
    drops = [x[: x.index("c->keyData = keydata")].count("KeylessKeyFree") for x in (d, e)]
    grab(whole("stdx_tls_ecdsa_sign"), r"if \((c->keyData)\) \{ KeylessKeyFreeExtern\(c->keyData\); \} c->keyData = keydata")
    return [old == 1, rc0 == 2, rc1 == rc0 - min(drops), rc1 != rc0 - 1], "re-init over a context that already owns a key"


FINDINGS = {"F1_tz_rule_hours": tz_hours, "F2_tz_rule_negative": tz_negative, "F3_ecdsa_zero_capacity": ecdsa_zero_capacity,
            "F4_asym_reinit_ref_leak": ac_ref_leak, "F5_ecdsa_output_leak": ecdsa_leak}
