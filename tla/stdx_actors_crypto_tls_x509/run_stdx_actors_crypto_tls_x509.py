#!/usr/bin/env python3
"""Formal verification runner for stdx.actors, stdx.crypto.x509, and stdx.net.tls.

Runs:
1. Anchor verification against real stdx sources (--stdx / STDX_ROOT).
2. Source defect audit emitting non-blocking [FIND] items with exact file:line.
3. Exact Python BFS model checking of StdxActorsTlsX509 + 6 negative control faults.
4. Z3 SMT verification (check_stdx_actors_tls_x509_smt.py, timeout=15000).
5. TLC verification (via TLC_HOME or JAVA+TLA2TOOLS_JAR or tlc) matching BFS counts.
"""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
DEFAULT_STDX = "repos/cjcj-stdx"
MODEL = "StdxActorsTlsX509"
CFG = (HERE / (MODEL + ".cfg")).read_text()

FAULTS = {
    "double_complete": "ActorSingleCompletionOK",
    "fifo_order": "ActorFifoConservationOK",
    "drop_drain": "ActorShutdownDrainOK",
    "fail_open_verify": "TlsVerifyGateOK",
    "trunc_eof": "TlsCloseNotifyOK",
    "tls_rehandshake": "TlsLifecycleMonotonicOK",
}


def bound(name):
    return int(re.search(rf"\b{name}\s*=\s*(\d+)", CFG)[1])


def verify_anchors(stdx_root: Path):
    data = json.loads((HERE / "anchors.json").read_text())
    assert data.get("repo") == "cangjie-stdx", f"Expected repo=cangjie-stdx, got {data.get('repo')}"
    checked_files = 0
    checked_symbols = 0
    for entry in data["anchors"]:
        assert entry.get("repo") == "cangjie-stdx"
        fpath = stdx_root / entry["file"]
        if not fpath.is_file():
            raise AssertionError(f"Missing anchor file: {fpath}")
        text = fpath.read_text(errors="replace")
        checked_files += 1
        for sym in entry["symbols"]:
            if not re.search(rf"\b{re.escape(sym)}\b", text):
                raise AssertionError(f"Missing symbol '{sym}' in {entry['file']}")
            checked_symbols += 1
    print(f"[PASS] Anchors verified: {checked_files} files, {checked_symbols} symbols in {stdx_root}")


def find_line(text: str, pattern: str) -> int:
    m = re.search(pattern, text, re.MULTILINE | re.DOTALL)
    if not m:
        return 0
    return text.count("\n", 0, m.start()) + 1


def audit_sources(stdx_root: Path) -> int:
    """Detect real concurrency/security/protocol defects in stdx sources as non-blocking [FIND]."""
    findings = []

    def report(rel_path: str, line: int, severity: str, title: str, detail: str):
        findings.append((rel_path, line, severity, title, detail))
        print(f"[FIND] [{severity}] {rel_path}:{line} — {title}: {detail}")

    # 1. actors/actor_future.cj: get(timeout <= Duration.Zero) calls unbounded blocking get()
    p = "src/stdx/actors/actor_future.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"if\s*\(\s*timeout\s*<=\s*Duration\.Zero\s*\)\s*\{\s*return\s+Some\(\s*get\(\)\s*\)")
    if ln:
        report(
            p, ln, "BUG",
            "ActorFuture.get(timeout <= 0) blocks indefinitely",
            "When timeout <= Duration.Zero, get(timeout) calls unbounded get() instead of non-blocking poll/None.",
        )

    # 2. actors/actors.cj: startActorLoop exits immediately on hasPendingCancellation without draining mailbox
    p = "src/stdx/actors/actors.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"if\s*\(\s*Thread\.currentThread\.hasPendingCancellation\s*\)\s*\{\s*return\s*\}")
    if ln:
        report(
            p, ln, "BUG",
            "SequentialDispatcher stops without draining queued futures",
            "startActorLoop returns immediately on cancellation; queued ActorFutures never complete and waiters deadlock.",
        )

    # 3. actors/mailbox.cj vs priority_queue.cj: BoundedMailbox silently ignores out-of-range priorities
    p = "src/stdx/actors/mailbox.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"public\s+func\s+add\(item:\s*Item,\s*_:\s*Int64\):\s*Unit")
    if ln:
        report(
            p, ln, "LOW",
            "BoundedMailbox ignores priority validation",
            "BoundedMailbox.add drops priority without validating [1..10], unlike BoundedPriorityMailbox (which throws).",
        )

    # 4. crypto/x509/der_cert.cj: ExtKeyUsage.init silently coerces unknown EKU (> TimeStamping) to AnyKey (0)
    p = "src/stdx/crypto/x509/der_cert.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"public\s+init\(keys:\s*Array<UInt16>\)\s*\{[^}]*keys\[i\]\s*>\s*TimeStamping\)\s*\{\s*AnyKey")
    if ln:
        report(
            p, ln, "HIGH",
            "ExtKeyUsage.init fail-open coercion to AnyKey and in-place mutation",
            "Out-of-range/unknown EKU (>6, incl. UnknownKey=7) is rewritten in-place to AnyKey (0 = unrestricted).",
        )

    # 5. crypto/x509/native/der_cert.c: DYN_CJGetX509KeyUsage reserved bit leak into KeyUsage.DecipherOnly
    p = "src/stdx/crypto/x509/native/der_cert.c"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"keyUsage\s*\|=\s*\(uint16_t\)usageData\[1\]\s*<<\s*bitS8;")
    if ln and re.search(r"if\s*\(\(keyUsage\s*&\s*\(uint16_t\)\(KU_DECIPHER_ONLY\)\)\s*!=\s*0\)", txt):
        report(
            p, ln, "MED",
            "DYN_CJGetX509KeyUsage leaks reserved byte-1 bits into DecipherOnly (0x0100)",
            "When usageData[1] has bit 0x01 set without 0x80 (KU_DECIPHER_ONLY), clearMask is skipped and 0x0100 is returned as DecipherOnly.",
        )

    # 6. crypto/x509/native/der_cert.c: DYN_CJVerifyX509Cert fails on duplicate root certs & omits EKU purpose check
    ln = find_line(txt, r"if\s*\(X509StoreRawCert\(chains,\s*&rawRoots->buffer\[i\]\.content")
    if ln:
        report(
            p, ln, "MED",
            "DYN_CJVerifyX509Cert aborts on duplicate root CA and lacks EKU purpose verification",
            "X509_STORE_add_cert returns 0 on duplicate root certs (treated as status=-1 -> X509Exception), and no X509_VERIFY_PARAM_set_purpose is configured.",
        )

    # 7. crypto/x509/certificate.cj: matchWildcard matches IPv4 literals & matchDnsName exact-matches illegal wildcards
    p = "src/stdx/crypto/x509/certificate.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln_exact = find_line(txt, r"if\s*\(lowerPattern\s*==\s*lowerDnsName\)\s*\{\s*return\s+true\s*\}")
    ln_wild = find_line(txt, r"private\s+static\s+func\s+matchWildcard\(")
    if ln_exact and ln_wild and "isIpLiteral" not in txt:
        report(
            p, ln_wild, "HIGH",
            "X509Certificate.matchDnsName/matchWildcard violates RFC 6125 for IPv4 wildcards and literal wildcards",
            "matchWildcard accepts wildcard '*.0.0.1' against IPv4 '127.0.0.1'; exact-match at line "
            f"{ln_exact} runs before wildcard validation (accepts '*.com' == '*.com') and does not normalize trailing dots.",
        )

    # 8. net/tls/handshake.cj: customVerifyCallback fails OPEN (returns 1) when bridge or callback missing
    p = "src/stdx/net/tls/handshake.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"func\s+customVerifyCallback\([^)]*\):\s*Int32[\s\S]*?return\s+1\s*\}")
    if ln:
        m = re.search(r"func\s+customVerifyCallback\([^)]*\):\s*Int32[\s\S]*?(return\s+1)\s*\}", txt)
        ret_ln = text_line(txt, m.start(1)) if m else ln
        report(
            p, ret_ln, "CRITICAL",
            "customVerifyCallback fails OPEN (returns 1 = accept) when Bridge or callback is missing",
            "If Bridge.findByContext(context) or certificateVerifyCallback is None, OpenSSL receives 1 (verified) instead of 0 (reject).",
        )

    # 9. net/tls/handshake.cj: CertificateVerifyMode.CustomCA also loads systemRootCerts() + OpenSSL default paths
    ln = find_line(txt, r"case\s+CustomCA\(items\)\s*=>[\s\S]*?configureCustomCA\(context,\s*X509Certificate\.systemRootCerts\(\)")
    if ln:
        m = re.search(r"case\s+CustomCA\(items\)\s*=>[\s\S]*?(configureCustomCA\(context,\s*X509Certificate\.systemRootCerts\(\))", txt)
        sys_ln = text_line(txt, m.start(1)) if m else ln
        report(
            p, sys_ln, "HIGH",
            "CertificateVerifyMode.CustomCA merges systemRootCerts(), defeating custom CA pinning",
            "CustomCA appends OS systemRootCerts() (on top of SSL_CTX_set_default_verify_paths), allowing any public CA to verify the peer and failing on duplicate CA certs.",
        )

    # 10. net/tls/native/tls_keys_certs.c: CJ_TLS_DYN_VerifyCallback does not populate X509_STORE_CTX verified chain
    p = "src/stdx/net/tls/native/tls_keys_certs.c"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"extern\s+int\s+CJ_TLS_DYN_VerifyCallback\(")
    if ln:
        fn_body = txt[txt.find("CJ_TLS_DYN_VerifyCallback"):]
        if "X509_STORE_CTX_set0_verified_chain" not in fn_body:
            report(
                p, ln, "MED",
                "CJ_TLS_DYN_VerifyCallback never sets verified chain on X509_STORE_CTX",
                "After CustomVerify succeeds, SSL_get0_verified_chain() is NULL so TlsSocket.peerCertificate returns None/empty.",
            )

    # 11. net/tls/tls_utils.cj: setProtoVersions fails open on unsupported-only version list (e.g. [TLCP])
    p = "src/stdx/net/tls/tls_utils.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"case\s*\(\s*false,\s*false\s*\)\s*=>\s*return")
    if ln:
        report(
            p, ln, "MED",
            "setProtoVersions silently falls back to default V1_2..V1_3 when supportedVersions has no V1_2/V1_3",
            "Passing supportedVersions=[TlsVersion.TLCP] hits case (false, false) => return instead of throwing TlsException.",
        )

    # 12. net/tls/tls_utils.cj: hostnameForVerify does not strip IPv6 brackets/zone ID unlike hostnameInSNI
    ln = find_line(txt, r"func\s+hostnameForVerify\(name:\s*String\):\s*String")
    if ln:
        fn_end = txt.find("}", txt.find("func hostnameForVerify"))
        body = txt[txt.find("func hostnameForVerify"):fn_end]
        if "b'['" not in body and "b'%'" not in body:
            report(
                p, ln, "MED",
                "hostnameForVerify does not strip IPv6 brackets '[...]' or zone IDs",
                "Bracketed IPv6 serverName like '[::1]' fails X509_VERIFY_PARAM_set1_ip_asc in native/hostname.c and falls back to DNS matching.",
            )

    # 13. net/tls/tls_socket.cj: KeylessTlsServerConfig server() drops session argument and leaks keylessCallback
    p = "src/stdx/net/tls/tls_socket.cj"
    txt = (stdx_root / p).read_text(errors="replace")
    ln = find_line(txt, r"HandshakeConfig\.KeylessServer\(serverConfig,\s*None\)")
    if ln:
        report(
            p, ln, "MED",
            "TlsSocket.server(KeylessTlsServerConfig) drops session parameter and leaks keylessCallback map entries",
            "Passes None instead of session to HandshakeConfig.KeylessServer, and entries inserted in TlsSocket.keylessCallback are never removed on close().",
        )

    # 14. net/tls/tls_socket.cj: connect() finally block calls this.readTimeout instead of socket.readTimeout
    ln = find_line(txt, r"if\s*\(!socket\.isClosed\(\)\)\s*\{\s*readTimeout\s*=\s*timeoutsBefore\[0\]")
    if ln:
        report(
            p, ln, "LOW",
            "TlsSocket.connect() finally restores timeout through closed-checked self property",
            "Concurrent close() transitions state to SocketClosed before socket.isClosed() becomes true, causing finally to throw TlsException and mask handshake errors.",
        )

    print(f"[AUDIT] Completed source audit: {len(findings)} non-blocking [FIND] item(s)")
    return len(findings)


def text_line(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


# ---------------------------------------------------------------------------
# Exact Python BFS matching StdxActorsTlsX509.tla state-for-state
# ---------------------------------------------------------------------------

PHASE_ORD = {"ready": 0, "handshake": 1, "connected": 2, "closed": 3}


def check_invariants(state, max_msg, cap):
    (
        next_msg, q1, q2, sem_cnt, fut_state, exec_cnt, post_prio, completed_seq, actor_phase,
        tls_phase, max_tls_phase, cert_ok, tls_ver, tls_alpn, sent_cn, rcvd_cn, peer_eof, read_res,
    ) = state

    # ActorSingleCompletionOK
    for m in range(max_msg):
        if exec_cnt[m] > 1:
            return "ActorSingleCompletionOK"
        if (exec_cnt[m] == 0) != (fut_state[m] in ("unposted", "pending")):
            return "ActorSingleCompletionOK"
        if (exec_cnt[m] == 1) != (fut_state[m] in ("okay", "exc")):
            return "ActorSingleCompletionOK"

    # ActorFifoConservationOK
    if sem_cnt != len(q1) + len(q2) or len(q1) > cap or len(q2) > cap:
        return "ActorFifoConservationOK"
    for m in range(max_msg):
        mid = m + 1
        in_q = (mid in q1) or (mid in q2)
        if (fut_state[m] == "pending") != in_q:
            return "ActorFifoConservationOK"
    if (1 in q1) and (1 in q2):
        return "ActorFifoConservationOK"
    if max_msg >= 2 and post_prio[0] > 0 and post_prio[0] == post_prio[1] and len(completed_seq) >= 1:
        if completed_seq[0] != 1:
            return "ActorFifoConservationOK"

    # ActorShutdownDrainOK
    if actor_phase == "stopped":
        if sem_cnt != 0 or any(fs == "pending" for fs in fut_state):
            return "ActorShutdownDrainOK"

    # TlsVerifyGateOK
    if tls_phase == "connected":
        if (not cert_ok) or tls_ver not in ("v1_2", "v1_3") or tls_alpn not in ("none", "h2"):
            return "TlsVerifyGateOK"

    # TlsCloseNotifyOK
    if read_res == "eof" and not (rcvd_cn or sent_cn):
        return "TlsCloseNotifyOK"
    if peer_eof and (not rcvd_cn) and (not sent_cn) and tls_phase == "connected" and read_res != "trunc_err":
        return "TlsCloseNotifyOK"

    # TlsLifecycleMonotonicOK
    if PHASE_ORD[tls_phase] != max_tls_phase:
        return "TlsLifecycleMonotonicOK"

    return None


def next_states(state, max_msg, cap, fault):
    (
        next_msg, q1, q2, sem_cnt, fut_state, exec_cnt, post_prio, completed_seq, actor_phase,
        tls_phase, max_tls_phase, cert_ok, tls_ver, tls_alpn, sent_cn, rcvd_cn, peer_eof, read_res,
    ) = state
    actor_tail = (tls_phase, max_tls_phase, cert_ok, tls_ver, tls_alpn, sent_cn, rcvd_cn, peer_eof, read_res)
    actor_head = (next_msg, q1, q2, sem_cnt, fut_state, exec_cnt, post_prio, completed_seq, actor_phase)

    out = []

    # ActorPost(p) for p in {1, 2}
    if actor_phase == "running" and next_msg <= max_msg:
        idx = next_msg - 1
        for p in (1, 2):
            if (p == 1 and len(q1) < cap) or (p == 2 and len(q2) < cap):
                nq1 = q1 + (next_msg,) if p == 1 else q1
                nq2 = q2 + (next_msg,) if p == 2 else q2
                nfs = fut_state[:idx] + ("pending",) + fut_state[idx + 1:]
                npp = post_prio[:idx] + (p,) + post_prio[idx + 1:]
                out.append((("ActorPost", p), (next_msg + 1, nq1, nq2, sem_cnt + 1, nfs, exec_cnt, npp, completed_seq, actor_phase) + actor_tail))

    # ActorDequeueExec(outcome)
    if actor_phase in ("running", "draining") and sem_cnt > 0:
        use_q2 = len(q2) > 0
        src_q = q2 if use_q2 else q1
        pop_back = (fault == "fifo_order") and (len(src_q) > 1)
        m = src_q[-1] if pop_back else src_q[0]
        rem_q = src_q[:-1] if pop_back else src_q[1:]
        nq1 = q1 if use_q2 else rem_q
        nq2 = rem_q if use_q2 else q2
        idx = m - 1
        for outcome in ("okay", "exc"):
            nfs = fut_state[:idx] + (outcome,) + fut_state[idx + 1:]
            nec = exec_cnt[:idx] + (exec_cnt[idx] + 1,) + exec_cnt[idx + 1:]
            out.append((("ActorDequeueExec", outcome), (next_msg, nq1, nq2, sem_cnt - 1, nfs, nec, post_prio, completed_seq + (m,), actor_phase) + actor_tail))

    # ActorRequestCancel
    if actor_phase == "running":
        nphase = "stopped" if fault == "drop_drain" else ("stopped" if sem_cnt == 0 else "draining")
        out.append((("ActorRequestCancel",), (next_msg, q1, q2, sem_cnt, fut_state, exec_cnt, post_prio, completed_seq, nphase) + actor_tail))

    # ActorFinishDrain
    if actor_phase == "draining" and sem_cnt == 0:
        out.append((("ActorFinishDrain",), (next_msg, q1, q2, sem_cnt, fut_state, exec_cnt, post_prio, completed_seq, "stopped") + actor_tail))

    # ActorFaultDoubleComplete(m)
    if fault == "double_complete":
        for m in range(1, max_msg + 1):
            idx = m - 1
            if fut_state[idx] in ("okay", "exc") and exec_cnt[idx] < 2:
                nf = "exc" if fut_state[idx] == "okay" else "okay"
                nfs = fut_state[:idx] + (nf,) + fut_state[idx + 1:]
                nec = exec_cnt[:idx] + (exec_cnt[idx] + 1,) + exec_cnt[idx + 1:]
                out.append((("ActorFaultDoubleComplete", m), (next_msg, q1, q2, sem_cnt, nfs, nec, post_prio, completed_seq, actor_phase) + actor_tail))

    # TlsStartHandshake
    if tls_phase == "ready":
        out.append((("TlsStartHandshake",), actor_head + ("handshake", 1, cert_ok, tls_ver, tls_alpn, sent_cn, rcvd_cn, peer_eof, read_res)))

    # TlsVerifyCert
    if tls_phase == "handshake" and not cert_ok:
        out.append((("TlsVerifyCert",), actor_head + (tls_phase, max_tls_phase, True, tls_ver, tls_alpn, sent_cn, rcvd_cn, peer_eof, read_res)))

    # TlsCompleteHandshake(v, a)
    if tls_phase == "handshake" and (cert_ok or fault == "fail_open_verify"):
        for v in ("v1_2", "v1_3"):
            for a in ("none", "h2"):
                out.append((("TlsCompleteHandshake", v, a), actor_head + ("connected", 2, cert_ok, v, a, sent_cn, rcvd_cn, peer_eof, read_res)))

    # TlsRecvCloseNotify
    if tls_phase == "connected" and not rcvd_cn and not peer_eof:
        out.append((("TlsRecvCloseNotify",), actor_head + (tls_phase, max_tls_phase, cert_ok, tls_ver, tls_alpn, sent_cn, True, peer_eof, "eof")))

    # TlsSendCloseNotify
    if tls_phase == "connected" and not sent_cn:
        out.append((("TlsSendCloseNotify",), actor_head + (tls_phase, max_tls_phase, cert_ok, tls_ver, tls_alpn, True, rcvd_cn, peer_eof, read_res)))

    # TlsPeerTransportEof
    if tls_phase == "connected" and not peer_eof:
        nres = "eof" if fault == "trunc_eof" else ("eof" if (rcvd_cn or sent_cn) else "trunc_err")
        out.append((("TlsPeerTransportEof",), actor_head + (tls_phase, max_tls_phase, cert_ok, tls_ver, tls_alpn, sent_cn, rcvd_cn, True, nres)))

    # TlsClose
    if tls_phase in ("ready", "handshake", "connected"):
        nsent = True if tls_phase == "connected" else sent_cn
        out.append((("TlsClose",), actor_head + ("closed", 3, cert_ok, tls_ver, tls_alpn, nsent, rcvd_cn, peer_eof, read_res)))

    # TlsFaultRehandshake
    if fault == "tls_rehandshake" and tls_phase in ("connected", "closed"):
        out.append((("TlsFaultRehandshake",), actor_head + ("handshake", max_tls_phase, cert_ok, tls_ver, tls_alpn, sent_cn, rcvd_cn, peer_eof, read_res)))

    return out


def bfs(fault="none"):
    max_msg, cap = bound("MaxMsg"), bound("Cap")
    initial = (
        1, (), (), 0, ("unposted",) * max_msg, (0,) * max_msg, (0,) * max_msg, (), "running",
        "ready", 0, False, "none", "none", False, False, False, "idle",
    )
    inv0 = check_invariants(initial, max_msg, cap)
    if inv0:
        raise AssertionError(f"Initial state violates {inv0}")
    seen = {initial}
    todo = deque([(initial, ())])
    transitions = 0

    while todo:
        st, trace = todo.popleft()
        for op, nxt in next_states(st, max_msg, cap, fault):
            transitions += 1
            inv = check_invariants(nxt, max_msg, cap)
            if inv:
                if FAULTS.get(fault) != inv:
                    raise AssertionError(f"BFS fault={fault} violated unexpected {inv} via {trace + (op,)}")
                print(f"[NEG] BFS {fault} violates {inv} via {trace + (op,)}")
                return None
            if nxt not in seen:
                seen.add(nxt)
                todo.append((nxt, trace + (op,)))

    if fault != "none":
        raise AssertionError(f"BFS missed expected violation for fault={fault}")
    print(f"[PASS] BFS {len(seen)} distinct states, {transitions} transitions")
    return len(seen), transitions


def tlc_command():
    local = Path(os.getenv("TLC_HOME", ".tools/tla"))
    java = os.getenv("JAVA") or shutil.which("java")
    if not java and (local / "jre/bin/java").is_file():
        java = str(local / "jre/bin/java")
    if "TLA2TOOLS_JAR" in os.environ:
        jar = Path(os.environ["TLA2TOOLS_JAR"]).resolve()
        if not java or not jar.is_file():
            raise RuntimeError("TLA2TOOLS_JAR requires readable jar and Java")
    else:
        dirs = [local, HERE, HERE / ".tools", Path("/usr/share/java"), Path("/usr/local/lib"), Path("/opt"), Path("/tmp")]
        jar = next((d / "tla2tools.jar" for d in dirs if (d / "tla2tools.jar").is_file()), None)
    if java and jar:
        return [java, "-Xmx512m", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC"]
    exe = shutil.which("tlc")
    return [exe] if exe else None


def run_tlc(counts, deadline):
    cmd = tlc_command()
    if not cmd:
        print("[SKIP] TLC unavailable; set JAVA and TLA2TOOLS_JAR to enable")
        return
    for fault in ("none", *FAULTS):
        with tempfile.TemporaryDirectory(prefix=".tlc-", dir=HERE) as tmp:
            work = Path(tmp)
            shutil.copyfile(HERE / (MODEL + ".tla"), work / (MODEL + ".tla"))
            (work / (MODEL + ".cfg")).write_text(CFG.replace('Fault = "none"', f'Fault = "{fault}"'))
            flags = (
                f" -XX:-UsePerfData -Duser.home={tmp} -Djava.io.tmpdir={tmp}"
                " -Duser.language=en -Duser.country=US"
            )
            env = dict(os.environ, TMPDIR=tmp, HOME=tmp, JAVA_TOOL_OPTIONS=os.getenv("JAVA_TOOL_OPTIONS", "") + flags)
            res = subprocess.run(
                cmd + ["-workers", "1", "-config", MODEL + ".cfg", MODEL],
                cwd=work,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=max(5.0, deadline - time.monotonic()),
            )
            out = res.stdout
            if fault != "none":
                inv = FAULTS[fault]
                if not res.returncode or f"Invariant {inv} is violated" not in out:
                    raise AssertionError(f"TLC expected {inv} for fault={fault}\n{out}")
                print(f"[NEG] TLC {fault} violates {inv}")
                continue
            m = re.search(r"([\d,]+) states generated, ([\d,]+) distinct states found, 0 states left", out)
            if res.returncode or not m or "No error has been found" not in out:
                raise AssertionError(f"TLC did not complete cleanly\n{out}")
            generated, distinct = (int(x.replace(",", "")) for x in m.groups())
            if (distinct, generated - 1) != counts:
                raise AssertionError(f"TLC ({distinct}, {generated - 1}) != BFS {counts}\n{out}")
            print(f"[PASS] TLC matches BFS exactly: {distinct} distinct states, {generated - 1} transitions")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stdx",
        type=Path,
        default=Path(os.getenv("STDX_ROOT", DEFAULT_STDX)),
        help="Path to cangjie-stdx checkout",
    )
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")

    t0 = time.monotonic()
    deadline = t0 + 180.0
    stdx_root = args.stdx.resolve()

    verify_anchors(stdx_root)
    findings = audit_sources(stdx_root)

    counts = bfs("none")
    for fault in FAULTS:
        bfs(fault)

    sys.stdout.flush()
    subprocess.run(
        [sys.executable, "-B", str(HERE / "check_stdx_actors_tls_x509_smt.py")],
        cwd=HERE,
        timeout=max(5.0, deadline - time.monotonic()),
        check=True,
    )

    run_tlc(counts, deadline)
    elapsed = time.monotonic() - t0
    print(f"[PASS] stdx_actors_crypto_tls_x509 complete in {elapsed:.2f}s ({findings} non-blocking [FIND])")


if __name__ == "__main__":
    main()
