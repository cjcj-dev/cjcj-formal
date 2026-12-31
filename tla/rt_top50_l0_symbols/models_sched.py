"""Network, scheduler and exception-handling models."""
from common import *

BL = b" \t\r\n"


def stream_wait(mut):
    ns, now, top = B("ns"), B("now"), V(2**63 - 1)
    lim = ns if mut == "limit_not_clamped" else If(UGT(ns, top), top, ns)
    room = BoolVal(True) if mut == "deadline_wraps" else ULT(ns, ~V(0) - now)
    dl = If(And(ns != ~V(0), room), now + ns, ~V(0))
    return [ns != 0, ULT(now, V(1 << 63)), Or(lim < 0, ULT(dl, now), And(ULT(ns, V(1 << 62)), dl - now != ns))]


def completion(ch, mut):
    slots = count = 0
    if ch(2):
        return None                      # ns==0, no ring, ring full or fd closing
    slots += 1
    if ch(2) == 0:                       # SQE not queued
        if mut != "slot_leak":
            slots -= 1
        return "operation slot leaked on enqueue failure" if slots or count else None
    res, reason = [5, 0, -125, -11, -22, -95, -4, -104][ch(8)], [0, 110][ch(2)]
    if res == -125 and reason and mut != "cancel_reason_ignored":
        r = -reason
    elif res in ((-11, -22, -95) if mut == "eintr_not_retried" else (-11, -22, -95, -4)):
        r = "FALLBACK"
    else:
        r = res
    if r in (-11, -22, -95, -4):
        return "retryable errno %s escaped" % r
    if res == -125 and reason and r != -reason:
        return "timeout reported as ECANCELED"


def accept(ch, mut):
    lock, fds, nxt, got = 0, set(), 0, None

    def fin(ret=None):
        if lock:
            return "returned with the read lock held"
        if fds != ({ret} if ret else set()):
            return "descriptors left open %s" % sorted(fds)
    if ch(3) or ch(2):
        return fin()                     # parse failure, UDP, lock failure
    lock = 1
    timed, tcp, want = ch(2), ch(2), ch(2)
    for _ in range(3):
        if tcp:
            s = ch(4)                    # accepted, EAGAIN, error, fallback
            if s == 0:
                nxt += 1
                fds.add(nxt)
                p = ch(3) if want else 0  # peer name ok, ENOTCONN, other error
                if p:
                    if mut != "peer_failure_leaks_fd":
                        fds.discard(nxt)
                    if p == 1 and not (timed and ch(2)):
                        continue
                    lock = 0
                    return fin()
                got = nxt
                break
            if s == 1 and ch(2):
                continue
            if s in (1, 2):
                lock = 1 if mut == "error_keeps_lock" else 0
                return fin()
        r = ch(4)                        # accepted, EAGAIN, transient, error
        if r == 0:
            nxt += 1
            fds.add(nxt)
            got = nxt
            break
        if r == 3 or timed and ch(2):
            lock = 0
            return fin()
        if r == 2:
            continue
        c = ch(4)                        # completion: fd, fallback, transient, error
        if c == 0:
            nxt += 1
            fds.add(nxt)
            got = nxt
            break
        if c == 3 or c == 1 and ch(2):
            lock = 0
            return fin()
    if got is None:
        raise Cut
    lock = 0
    if ch(2):                            # poller registration failure
        if mut != "register_failure_leaks_fd":
            fds.discard(got)
        return fin()
    return fin(got)


def recv(ch, mut):
    if ch(3):
        return None                      # bad argument, parse failure, lock failure
    lock, timed, tcp, now = 1, ch(2), ch(2), 0
    for _ in range(4):
        expired = timed and now >= 1
        now += 1
        done = None
        if tcp:
            s = ch(4)                    # data, EAGAIN, error, fallback
            if s == 1:
                if ch(2) == 0:
                    continue
                done = "wait"
            elif s != 3:
                done = "tcp"
        if not done:
            r = ch(4)                    # data, EINTR, EAGAIN, error
            if r in (0, 3):
                done = "sys"
            elif expired and not (r == 1 and mut == "eintr_ignores_deadline"):
                done = "timeout"
            elif r == 1:
                if expired:
                    return "expired deadline retried after EINTR"
                continue
            elif ch(2):
                done = "completion"
            elif ch(2):
                done = "park"
        if done:
            if not (mut == "wait_error_keeps_lock" and done == "wait" or mut == "timeout_keeps_lock" and done == "timeout"):
                lock -= 1
            return "lock balance %d at %s return" % (lock, done) if lock else None
    raise Cut


def connect(ch, mut):
    if ch(4):
        return None                      # bad argument, parse failure, UDP, lock failure
    lock, conn = 1, None
    steps = ["bind"] if ch(2) else []
    if steps and ch(2):
        lock -= 0 if mut == "bind_error_keeps_lock" else 1
        return "write lock balance %d after bind error" % lock if lock else None
    r = ch(3)                            # connected, EINPROGRESS, error
    kernel = r == 0
    if r == 0:
        conn = ch(2) == 0
    elif r == 2 or ch(2) or ch(2):       # error, poller registration failure, wait failure
        conn = False
    else:
        so = ch(3)                       # getsockopt error, SO_ERROR set, zero
        kernel = so == 2
        conn = so == 2 or so == 1 and mut == "so_error_ignored"
    lock -= 1
    if lock:
        return "write lock balance %d" % lock
    if conn and not kernel:
        return "refused connection reported as connected"


def new_core(ch, mut):
    cached = ch(3)                       # none, reusable, stack reset failure
    reg, freed, cjt = ({"c": 1} if cached else {}), set(), ("c" if cached else None)
    if cached == 2:
        if mut != "stale_registry_entry":
            reg.pop("c")
        freed.add("c")
        cjt = None
    newly = False
    if cjt is None:
        if ch(2):
            return "freed thread still registered" if freed & set(reg) else None
        cjt, newly = "n", True
    if newly or mut == "always_register":
        reg[cjt] = reg.get(cjt, 0) + 1
    if freed & set(reg):
        return "freed thread still registered"
    if reg.get(cjt) != 1:
        return "thread registered %s times" % reg.get(cjt)


def core_align(mut):
    req, dflt, grow, pg = B("reqStk"), B("defStk"), Bool("stkGrow"), V(4096)
    al = If(req == 0, dflt, req & ~(pg - 1) if mut == "round_down" else (req + (pg - 1)) & ~(pg - 1))
    if mut != "minimum_dropped":
        al = If(And(grow, ULT(al, 8192)), V(8192), al)
    return [ULE(req, V(0xFFFFFFFF)), dflt & 4095 == 0, ULT(dflt, V(1 << 31)),
            Or(al & 4095 != 0, ULT(al, req), And(grow, ULT(al, 8192)))]


def stack_grow(mut):
    base, cur, req, resv, x = B("base"), B("cur"), B("req"), B("resv"), B("x")
    pg, need = V(4096), If(Bool("protectAndExpanded"), V(4096), V(0))
    al = (req + 4095) & ~V(4095)
    top0, top1 = base - cur, base - al
    lo = top1 - (V(0) if mut == "guard_page_not_opened" else need)
    hi = lo + (top0 - top1)
    fits = BoolVal(True) if mut == "reservation_check_dropped" else ULE(al, resv)
    grows = BoolVal(True) if mut == "shrink_allowed" else UGT(al, cur)
    rw = Or(UGE(x, top0 - need), And(UGE(x, lo), ULT(x, hi)))
    return [base & 4095 == 0, cur & 4095 == 0, resv & 4095 == 0, UGT(base, V(1 << 40)), ULT(base, V(1 << 47)),
            ULE(resv, V(1 << 30)), ULE(cur, resv), UGE(cur, pg), ULE(req, V(1 << 30)), fits, grows,
            Or(ULT(lo, base - resv - pg), And(UGE(x, top1 - need), ULT(x, base), Not(rw)), ULT(al, cur))]


def cgroup_dir(tail, mut):
    b = b"0::" + bytes(tail)
    end = b.find(b"\n") if b"\n" in b else len(b)
    res, stop = b"", end
    if end > 3:
        if b[stop - 1] == 13:
            stop -= 1
        while stop > 4 and b[stop - 1] == 47:
            stop -= 1
        if stop > 4 and b[3] == 47:
            bad = False
            for k in range(3, stop):
                if b[k] == 0:
                    bad = True
                if b[k] == 47 and k + 2 < stop and b[k + 1] == 46 and b[k + 2] == 46 and mut != "dotdot_accepted" and \
                        (k + 3 == stop and mut != "trailing_dotdot_accepted" or k + 3 < stop and b[k + 3] == 47):
                    bad = True
            if not bad:
                res = b[3:stop]
    if b".." in res.split(b"/"):
        return "escapes the cgroup root: %r" % res
    line = bytes(tail).split(b"\n")[0]
    want = (line[:-1] if line.endswith(b"\r") else line).rstrip(b"/")
    good = want[:1] == b"/" and b"\0" not in want and b".." not in want.split(b"/")
    if res != (want if good else b""):
        return "got %r want %r" % (res, want)


def scan(b, i, end):
    v, s, ok = 0, i, True
    while i < end and 48 <= b[i] <= 57:
        d = b[i] - 48
        if v > (2**64 - 1 - d) // 10:
            ok = False
        else:
            v = v * 10 + d
        i += 1
    return v, i, ok and i > s


CPU_RE = re.compile(rb"[ \t\r\n]*(max|\d+)(?=[ \t\r\n]|\Z)[ \t]*(?:\Z|[\r\n].*\Z|(\d+)[ \t\r\n]*\Z)", re.S)


def cpu_max(toks, mut):
    b, D = b"".join(toks), 100000
    n = len(b)

    def impl():
        i = q = 0
        while i < n and b[i] in BL:
            i += 1
        if i >= n:
            return 0, D
        if b[i:i + 3] == b"max" and (i + 3 == n or b[i + 3] in BL):
            i += 3
        else:
            q, i, ok = scan(b, i, n)
            if not ok or q == 0 or i < n and b[i] not in BL:
                return 0, D
        while i < n and b[i] in b" \t":
            i += 1
        if i >= n or b[i] in b"\r\n":
            return q, D
        p, e, ok = scan(b, i, n)
        if not ok or p == 0 and mut != "zero_period_accepted":
            return 0, D
        while e < n and b[e] in BL:
            e += 1
        if e != n and mut != "trailing_junk_accepted":
            return 0, D
        return q, p
    m, want = CPU_RE.match(b), (0, D)
    if m:
        q, p = 0 if m[1] == b"max" else int(m[1]), int(m[2]) if m[2] else D
        if q < 2**64 and 0 < p < 2**64 and (q or m[1] == b"max"):
            want = (q, p)
    if impl() != want:
        return "got %s want %s" % (impl(), want)


def scan_step(mut):
    v, d, top = B("v", 16), B("d", 16), V(0xFFFF, 16)
    ok = ULE(v, UDiv(top if mut else top - d, V(10, 16)))
    return [ULE(d, 9), ok != ULE(ZeroExt(8, v) * 10 + ZeroExt(8, d), 0xFFFF)]


def psi(toks, mut):
    b = b"".join(toks)

    def impl():
        at, n = 0, len(b)
        while at < n:
            end = at
            while end < n and b[end] != 10:
                end += 1
            if b[at:at + 4] == b"some" and (at + 4 == n or b[at + 4] in BL):
                i = at + 4
                while i < end:
                    while i < end and b[i] in BL:
                        i += 1
                    if b[i:min(end, i + 6)] == b"avg10=":
                        w, j, ok = scan(b, i + 6, end)
                        if not ok:
                            return 0
                        fr = dg = 0
                        if j < end and b[j] == 46:
                            j += 1
                            while j < end and 48 <= b[j] <= 57:
                                if dg < 2:
                                    fr = fr * 10 + b[j] - 48
                                dg += 1
                                j += 1
                            if dg == 1 and mut != "single_digit_not_scaled":
                                fr *= 10
                        if j < end and b[j] not in BL and mut != "junk_suffix_accepted":
                            return 0
                        return 10000 if w >= 100 and mut != "no_saturation" else w * 100 + fr
                    while i < end and b[i] not in BL:
                        i += 1
                return 0
            at = end + 1 if end < n else end
        return 0
    want = 0
    for ln in b.split(b"\n"):
        if re.match(rb"some(?=[ \t\r]|\Z)", ln):
            w = next((w for w in re.split(rb"[ \t\r]+", ln[4:]) if w.startswith(b"avg10=")), b"")
            m = re.fullmatch(rb"(\d+)(?:\.(\d*))?", w[6:])
            if m:
                want = min(10000, int(m[1]) * 100 + int((m[2] or b"").ljust(2, b"0")[:2]))
            break
    if impl() != want:
        return "got %d want %d" % (impl(), want)


def sleb1(b, p):
    if not 0 <= p < len(b) or b[p] & 0x80:
        return 0, p, False
    return (b[p] ^ 0x40) - 0x40, p + 1, True


def lsda(x, mut):
    b, entry, match = x
    n, reads = len(b), []

    def impl():
        p, clean = entry - 1, False

        def no():
            return "CLEANUP" if clean and mut != "cleanup_forgotten" else "NONE"
        for _ in range(40):
            if not 0 <= p < n and mut != "range_check_dropped":
                return no()
            reads.append(p)
            v, p, ok = sleb1(b, p)
            if not ok or p >= n:
                return no()
            if v > 0 and v in match:
                return v
            clean = clean or v == 0
            d, q, ok = sleb1(b, p)
            if not ok or d == 0:
                return no()
            p = (q if mut == "next_relative_to_wrong_base" else p) + d
        return no()
    got = impl()
    if any(not 0 <= r < n for r in reads):
        return "read outside the action table"
    pos, seen, filt = entry - 1, set(), []
    while 0 <= pos < n - 1 and pos not in seen and not b[pos] & 0x80:
        seen.add(pos)
        filt.append((b[pos] ^ 0x40) - 0x40)
        if b[pos + 1] & 0x80 or b[pos + 1] == 0:
            break
        pos += 1 + (b[pos + 1] ^ 0x40) - 0x40
    want = next((f for f in filt if f > 0 and f in match), "CLEANUP" if 0 in filt else "NONE")
    if got != want:
        return "got %s want %s" % (got, want)


LIT = re.compile(r"case (\d+)u64 => dmLit(8|16|32)\(cx, (.*?)\) /\* \"(.*?)\" \*/")


def stdpkg(x, mut):
    k, w, a, txt = x
    a = list(a)
    if mut == "byte_flipped":
        a[0] ^= 1 << 8
    if mut == "length_short":
        a[-1] -= 1
    raw = b"".join(v.to_bytes(8, "little") for v in a[:-1])
    if len(raw) != w or raw != txt.encode().ljust(w, b"\0") or a[-1] != len(txt):
        return "bytes %r length %d for %r" % (raw, a[-1], txt)
    if k >> 5 > 25 or k & 31 > 25:
        return "key %d is not a lowercase pair" % k


def pairkey(mut):
    a, b, c, d = [B(n) for n in "abcd"]
    sh = 4 if mut else 5
    return [And(UGE(x, 97), ULE(x, 122)) for x in (a, b, c, d)] + \
        [Or(a != c, b != d), ((a - 97) << sh) + b - 97 == ((c - 97) << sh) + d - 97]


def run():
    z3case("A30_StreamWait", stream_wait, ["limit_not_clamped", "deadline_wraps"],
           "park limit is non-negative and the owner deadline saturates instead of wrapping")
    enumcase("A30_SocketCompletion", runs(completion), ["slot_leak", "eintr_not_retried", "cancel_reason_ignored"],
             "enqueue failure releases the slot; retryable results fall back; cancellation reports its reason")
    enumcase("A30_SockAccept", runs(accept), ["error_keeps_lock", "peer_failure_leaks_fd", "register_failure_leaks_fd"],
             "paths of up to 3 iterations release the lock and close unreturned descriptors")
    enumcase("A30_SockRecv", runs(recv), ["wait_error_keeps_lock", "timeout_keeps_lock", "eintr_ignores_deadline"],
             "paths of up to 4 iterations release the lock once; expired deadlines stop after EINTR and EAGAIN")
    enumcase("A30_SockConnect", runs(connect), ["bind_error_keeps_lock", "so_error_ignored"],
             "bounded control-flow walk; SO_ERROR decides the asynchronous result")
    enumcase("A30_CJThreadNewCore", runs(new_core), ["stale_registry_entry", "always_register"],
             "cached, reset-failure and fresh paths each register the thread once")
    z3case("A30_CJThreadNewCore", core_align, ["round_down", "minimum_dropped"],
           "stack size is page aligned, covers a 32-bit request and respects the growable minimum")
    z3case("A30_TryStackGrow", stack_grow, ["guard_page_not_opened", "reservation_check_dropped", "shrink_allowed"],
           "the whole new stack is accessible and mprotect stays inside the reservation plus guard page")
    enumcase("A30_ResolveCgroupDir",
             each(lambda: (t for n in range(7) for t in itertools.product(b"/.a\0\r\n", repeat=n)), cgroup_dir),
             ["dotdot_accepted", "trailing_dotdot_accepted"],
             "membership paths up to 6 bytes over a 6-byte alphabet match a split-based reference and never climb")
    tk = [b"max", b"5", b"0", b" ", b"\t", b"\n", b"\r", b"x", b"18446744073709551616", b"18446744073709551615"]
    enumcase("A30_ParseCpuMax", each(lambda: (t for n in range(1, 6) for t in itertools.product(tk, repeat=n)), cpu_max),
             ["zero_period_accepted", "trailing_junk_accepted"],
             "token strings up to length 5 match a regular-expression reference including 64-bit overflow")
    z3case("A30_ParseCpuMax", scan_step, ["digit_not_subtracted"],
           "digit-accumulation guard is exactly the no-overflow condition (16-bit instance)")
    pt = [b"some", b"full", b" ", b"avg10=", b"avg60=", b"7", b".", b"100", b"\n", b"x"]
    enumcase("A30_ParsePsi",
             each(lambda: itertools.chain((t for n in range(1, 5) for t in itertools.product(pt, repeat=n)),
                                          ((b"some avg10=",) + t for n in range(5) for t in itertools.product(pt, repeat=n))),
                  psi), ["single_digit_not_scaled", "junk_suffix_accepted", "no_saturation"],
             "token strings match a split-and-regex reference, including saturation at 10000")
    enumcase("A30_LsdaActionChain",
             each(lambda: ((b, e, m) for n in range(1, 6) for b in itertools.product((0, 1, 2, 0x7F, 0x7E, 0x80), repeat=n)
                           for e in range(1, n + 2) for m in ((), (1,), (2,))), lsda),
             ["next_relative_to_wrong_base", "cleanup_forgotten", "range_check_dropped"],
             "action tables up to 5 single-byte SLEB fields match a chain reference, cycles included")
    body = BODY["A30_StdPkg"]
    cases = [(int(k), int(w), [int(a.strip().replace("u64", ""), 0) for a in args.split(",")], txt)
             for k, w, args, txt in LIT.findall(body)]
    out(len(cases) == body.count("=> dmLit") > 0 and len({c[0] for c in cases}) == len({c[3] for c in cases}) == len(cases),
        "table parse: %d literal arms, keys and names distinct" % len(cases))
    enumcase("A30_StdPkg", each(lambda: cases, stdpkg), ["byte_flipped", "length_short"],
             "every literal in the source equals its documented package name, padding and length")
    z3case("A30_StdPkg", pairkey, ["shift_4"], "two-letter keys are injective")
