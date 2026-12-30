#!/usr/bin/env python3
"""Bounded checks for std.net, std.process and std.time.

1. BFS of the NetSocketLifecycle.tla and ProcessLifecycle.tla state machines.
2. A port of the std.time calendar, offset and overflow arithmetic, with Int64
   trapping and truncating division, compared with an independent calendar.

Each model has negative controls that must fail. A [FIND] line is a defect of
the production logic that the model reproduces; the matching fixed variant must
pass. Needs only the Python standard library.

usage: bfs_stdlib_net_process_time.py [--tlc]
  --tlc  also run real TLC on both specs and on the expected-violation variants
         (JAVA and TLA2TOOLS_JAR as in scripts/verify_all.py)
exit:  0 everything behaved as expected, 1 otherwise
"""
import calendar
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = {"PASS": 0, "FIND": 0, "FAIL": 0}


def report(kind, name, detail=""):
    RESULTS[kind] += 1
    print(f"[{kind}] {name}" + (f": {detail}" if detail else ""), flush=True)


def expect(ok, name, detail=""):
    report("PASS" if ok else "FAIL", name, detail)


# --------------------------------------------------------------------- BFS --
def bfs(init, step, invs, final):
    """Return (states, {invariant: shortest trace})."""
    parent, queue, broken = {init: None}, deque([init]), {}
    while queue:
        s = queue.popleft()
        for name, inv in invs.items():
            if name not in broken and not inv(dict(s)):
                trace, cur = [], s
                while parent[cur]:
                    cur, label = parent[cur]
                    trace.append(label)
                broken[name] = trace[::-1]
        succ = list(step(dict(s)))
        if not succ and not final(dict(s)):
            broken.setdefault("Deadlock", [str(s)])
        for label, t in succ:
            t = tuple(sorted(t.items()))
            if t not in parent:
                parent[t] = (s, label)
                queue.append(t)
    return len(parent), broken


def upd(s, **kw):
    t = dict(s)
    t.update(kw)
    return t


# ------------------------------------------------------------- net sockets --
def net_model(holds_ref=True, exclusive=True, recheck=False, max_ops=1):
    readers, writers, closers = ("r1", "r2"), ("w1",), ("c1", "c2")
    users = readers + writers
    procs = users + closers
    init = dict(cnt=0, st="new", rd=False, wr=False, cell="NotCreated", lock="", native="none", disposes=0, bad="")
    init.update({p: "idle" for p in procs})
    init.update({"n" + u: 0 for u in users})
    session = ("check", "lock", "create", "recheck", "publish", "mark", "io", "leave")

    def after(s, p):
        return "done" if p in closers or s["n" + p] >= max_ops else "idle"

    def step(s):
        closing = s["st"] in ("closing", "disposed")
        for u in users:
            pc = s[u]
            if pc == "idle":
                busy = exclusive and s["rd" if u in readers else "wr"]
                t = upd(s, **{"n" + u: s["n" + u] + 1})
                if closing or busy:
                    yield f"{u}.refused", upd(t, **{u: after(t, u)})
                else:
                    yield f"{u}.start", upd(t, cnt=s["cnt"] + 1, rd=s["rd"] or u in readers,
                                            wr=s["wr"] or u in writers, **{u: "check"})
            elif pc == "check":
                yield f"{u}.read_state_", upd(s, **{u: {"Ready": "io", "Disposed": "leave"}.get(s["cell"], "lock")})
            elif pc == "lock" and not s["lock"]:
                if s["cell"] == "NotCreated":
                    yield f"{u}.lock", upd(s, lock=u, **{u: "create"})
                else:
                    yield f"{u}.lock_recheck", upd(s, **{u: "io" if s["cell"] == "Ready" else "leave"})
            elif pc == "create":
                yield f"{u}.create", upd(s, native="open", **{u: "recheck"})
                yield f"{u}.create_throws", upd(s, lock="", **{u: "leave"})
            elif pc == "recheck":
                if closing:
                    yield f"{u}.saw_closing", upd(s, cell="Disposed", native="closed", lock="",
                                                  disposes=s["disposes"] + 1, **{u: "leave"})
                else:
                    yield f"{u}.not_closing", upd(s, **{u: "publish"})
            elif pc == "publish":
                yield f"{u}.state_=Ready", upd(s, cell="Ready", **{u: "mark"})
            elif pc == "mark":
                yield f"{u}.markCreated", upd(s, st="prepared" if s["st"] == "new" else s["st"], lock="",
                                              native="shut" if recheck and closing else s["native"], **{u: "io"})
            elif pc == "io":
                yield f"{u}.io_ends", upd(s, bad="use_after_dispose" if s["native"] == "closed" else s["bad"],
                                          **{u: "leave"})
        for c in closers:
            pc = s[c]
            if pc == "idle":
                if closing:
                    yield f"{c}.close_noop", upd(s, **{c: "done"})
                elif s["cnt"] == 0:
                    yield f"{c}.close_idle", upd(s, st="disposed", rd=False, wr=False, **{c: "dispose"})
                else:
                    yield f"{c}.close_cas", upd(s, st="closing", cnt=s["cnt"] + holds_ref, **{c: "readcell"})
            elif pc == "readcell":
                yield f"{c}.shutdown_reads_{s['cell']}", upd(s, **{c: "shutdown" if s["cell"] == "Ready" else "leave"})
            elif pc == "shutdown":
                yield f"{c}.shutdown", upd(s, native="shut" if s["native"] == "open" else s["native"],
                                           bad="shutdown_after_dispose" if s["native"] == "closed" else s["bad"],
                                           **{c: "leave"})
        for p in procs:
            if s[p] == "leave":
                if p in closers and not holds_ref:
                    yield f"{p}.return", upd(s, **{p: "done"})
                else:
                    last = closing and s["cnt"] == 1
                    yield f"{p}.leave", upd(s, cnt=s["cnt"] - 1, rd=s["rd"] and p not in readers,
                                            wr=s["wr"] and p not in writers, **{p: "term" if last else after(s, p)})
            elif s[p] == "term":
                yield f"{p}.terminal", upd(s, cnt=0, st="disposed", rd=False, wr=False, **{p: "dispose"})
            elif s[p] == "dispose":
                own = s["cell"] == "Ready"
                yield f"{p}.dispose", upd(s, cell="Disposed", native="closed" if own else s["native"],
                                          disposes=s["disposes"] + own, **{p: after(s, p)})

    def done(s):
        return all(s[p] == "done" for p in procs)

    invs = {
        "NoUseAfterDispose": lambda s: not s["bad"] and not any(s[u] == "io" and s["native"] in ("closed", "none") for u in users),
        "SingleDispose": lambda s: s["disposes"] <= 1,
        "OneReaderOneWriter": lambda s: sum(s[u] in session for u in readers) <= 1,
        "NoLeak": lambda s: not done(s) or (s["st"] == "disposed" and s["cnt"] == 0 and s["native"] in ("none", "closed")),
        "CloseCancelsSessions": lambda s: not (s["st"] == "closing" and s["native"] == "open"
                                               and all(s[c] == "done" for c in closers) and any(s[u] == "io" for u in users)
                                               and all(s[u] != "mark" for u in users)),
    }
    return bfs(tuple(sorted(init.items())), step, invs, done)


# -------------------------------------------------------------- subprocess --
def proc_model(wait_mutex=True, stream_mutex=True, term_locked=False, reader_holds=False):
    waiters, timed = ("w1", "w2"), ("w2",)
    init = dict(child="run", pid="child", reaped=False, wlock="", slock="", fd="open", handle=True, closes=0,
                term="check", rdr="check", rlocal=False, output=1, bad=())
    init.update({w: "poll" for w in waiters})
    init.update({"r" + w: "" for w in waiters})

    def flag(s, x):
        return tuple(sorted(set(s["bad"]) | {x}))

    def step(s):
        if s["child"] == "run":
            yield "child_exits", upd(s, child="zombie")
        if s["pid"] == "free":
            yield "kernel_reuses_pid", upd(s, pid="other")
        if s["fd"] == "closed":
            yield "other_thread_reuses_fd", upd(s, fd="other")
        for w in waiters:
            pc, r = s[w], "r" + w
            if pc == "poll" and not (wait_mutex and s["wlock"]):
                t = upd(s, wlock=w if wait_mutex else "")
                yield f"{w}.poll", upd(t, **({r: "code", w: "unlock"} if s["reaped"] else {w: "waitpid"}))
            elif pc == "waitpid":
                if s["child"] == "zombie":
                    yield f"{w}.waitpid_reaps", upd(s, child="gone", pid="free", **{r: "code", w: "store"})
                elif s["child"] == "run":
                    yield f"{w}.waitpid_running", upd(s, **{w: "unlock"})
                else:
                    yield f"{w}.waitpid_ECHILD", upd(s, **{r: "echild", w: "unlock"})
            elif pc == "store":
                yield f"{w}.cache_code", upd(s, reaped=True, **{w: "unlock"})
            elif pc == "unlock":
                t = upd(s, wlock="" if s["wlock"] == w else s["wlock"])
                if s[r]:
                    yield f"{w}.unlock", upd(t, **{w: "slock"})
                else:
                    yield f"{w}.sleep", upd(t, **{w: "poll"})
                    if w in timed:
                        yield f"{w}.timeout", upd(t, **{r: "timeout", w: "done"})
            elif pc == "slock":
                if not (stream_mutex and s["slock"]) and not (reader_holds and s["rdr"] in ("load", "read")):
                    yield f"{w}.closeStdStream", upd(s, slock=w if stream_mutex else "", **{w: "closefd" if s["handle"] else "sunlock"})
            elif pc == "closefd":
                yield f"{w}.close(fd)", upd(s, closes=s["closes"] + 1, fd="closed",
                                            bad=flag(s, "close_foreign_fd") if s["fd"] == "other" else s["bad"], **{w: "invalidate"})
            elif pc == "invalidate":
                yield f"{w}.handle=INVALID", upd(s, handle=False, **{w: "sunlock"})
            elif pc == "sunlock":
                yield f"{w}.wait_returns", upd(s, slock="" if s["slock"] == w else s["slock"], **{w: "done"})
        if s["term"] == "check" and not (term_locked and s["wlock"]):
            yield "terminate.alive_check", upd(s, wlock="term" if term_locked else s["wlock"],
                                               term="kill" if s["pid"] == "child" else "notalive")
        elif s["term"] == "kill":
            yield "terminate.kill", upd(s, term="esrch" if s["pid"] == "free" else "sent",
                                        child="zombie" if s["pid"] == "child" and s["child"] == "run" else s["child"],
                                        bad=flag(s, "kill_foreign_pid") if s["pid"] == "other" else s["bad"])
        elif s["wlock"] == "term":
            yield "terminate.unlock", upd(s, wlock="")
        if s["rdr"] == "check" and not (reader_holds and s["slock"]):
            yield "reader.check_handle", upd(s, rdr="load" if s["handle"] else ("refused" if s["output"] else "error"))
        elif s["rdr"] == "load":
            yield "reader.load_fd", upd(s, rlocal=s["handle"], rdr="read")
        elif s["rdr"] == "read":
            if not s["rlocal"] or s["fd"] == "closed":
                yield "reader.EBADF", upd(s, rdr="error")
            elif s["fd"] == "other":
                yield "reader.read_foreign_fd", upd(s, rdr="error", bad=flag(s, "read_foreign_fd"))
            elif s["output"]:
                yield "reader.data", upd(s, output=0, rdr="load" if reader_holds else "check")
            elif s["child"] != "run":
                yield "reader.eof", upd(s, rdr="eof")

    def done(s):
        return all(s[w] == "done" for w in waiters) and s["term"] not in ("check", "kill") and s["rdr"] in ("eof", "error", "refused") and not s["wlock"]

    invs = {
        "WaitersAgree": lambda s: all(s["r" + w] != "echild" for w in waiters),
        "ReapOnce": lambda s: not s["reaped"] or s["child"] == "gone",
        "CloseOnce": lambda s: s["closes"] <= 1 and "close_foreign_fd" not in s["bad"],
        "NoZombieAfterWait": lambda s: s["child"] == "gone" or not any(s[w] == "done" and s["r" + w] == "code" for w in waiters),
        "NeverKillStranger": lambda s: "kill_foreign_pid" not in s["bad"],
        "NeverReadStranger": lambda s: "read_foreign_fd" not in s["bad"],
        "ReaderGetsAllOutput": lambda s: s["rdr"] != "error",
    }
    return bfs(tuple(sorted(init.items())), step, invs, done)


def check_machine(title, model, finds, controls, fixes):
    n, broken = model()
    unexpected = {k: v for k, v in broken.items() if k not in finds}
    expect(not unexpected, f"{title} production safety", f"{n} states" + (f", broken {unexpected}" if unexpected else ""))
    for inv, text in finds.items():
        if inv in broken:
            report("FIND", f"{title} {inv}", f"{text}; trace: " + " > ".join(broken[inv]))
        else:
            report("FAIL", f"{title} {inv}", "expected counterexample not found")
    for kw, inv in controls:
        n, broken = model(**kw)
        expect(inv in broken, f"{title} control {kw}", f"violates {inv}" if inv in broken else f"did NOT violate {inv}")
    for kw, invs in fixes:
        n, broken = model(**kw)
        left = [i for i in broken if i in invs or i not in finds]
        expect(not left, f"{title} fix {kw}", f"{n} states, {', '.join(invs)} hold" if not left else f"still broken {left}")


# --------------------------------------------------------------- std.time --
I64MAX, I64MIN = 2**63 - 1, -2**63
DAY = 86400


class Arith(Exception):
    """ArithmeticException, including the default Int64 overflow trap."""


def i64(x):
    if not I64MIN <= x <= I64MAX:
        raise Arith("Int64 overflow")
    return x


def tdiv(a, b):
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def tmod(a, b):
    return a - b * tdiv(a, b)


MAX_YEAR, MIN_YEAR = 999999999, -999999999
D400, D100, D4 = 365 * 400 + 97, 365 * 100 + 24, 365 * 4 + 1
UNIX_AD1 = (1969 * 365 + 1969 // 4 - 1969 // 100 + 1969 // 400) * DAY
MAX_DAYS = (MAX_YEAR - 1) * 365 + (MAX_YEAR - 1) // 4 - (MAX_YEAR - 1) // 100 + (MAX_YEAR - 1) // 400 + 365
MIN_DAYS = -(MAX_DAYS + 366)
SMAX, SMIN = MAX_DAYS * DAY, MIN_DAYS * DAY
MAX_OFFSET, MIN_OFFSET = 25 * 3600 + 3599, -(24 * 3600 + 3599)
MAX_UTC, MIN_UTC = SMAX - MIN_OFFSET, SMIN - MAX_OFFSET
BEFORE = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365]
MONTH = [0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def leap(y):
    return tmod(y, 4) == 0 and (tmod(y, 100) != 0 or tmod(y, 400) == 0)


def to_year_second(sec, century_fix=True):
    year, seconds = 1, sec
    if seconds < 0:
        seconds, year = i64(seconds - SMIN), MIN_YEAR
    days, rest = tdiv(seconds, DAY), tmod(seconds, DAY)
    year += 400 * tdiv(days, D400)
    days = tmod(days, D400)
    t = tdiv(days, D100)
    if century_fix:
        t -= t >> 2
    year, days = year + 100 * t, days - D100 * t
    year, days = year + 4 * tdiv(days, D4), tmod(days, D4)
    t = tdiv(days, 365)
    t -= t >> 2
    return year + t, rest + (days - 365 * t) * DAY


def ad1_to_year(y):
    n = y - 1
    return 365 * n + tdiv(n, 4) - tdiv(n, 100) + tdiv(n, 400)


def days_since_ad1(y):
    return -366 if y == 0 else ad1_to_year(y) if y > 0 else -(ad1_to_year(-y + 1) + 366)


def get_date(year, sec):
    days = tdiv(sec, DAY)
    if leap(year):
        if days == 59:
            return 2, 29
        days -= days > 59
    for idx in range(13):
        if days == BEFORE[idx]:
            return idx + 1, 1
        if days < BEFORE[idx]:
            return idx, days - BEFORE[idx - 1] + 1
    raise AssertionError("getDate")


def day_of_week(year, sec):
    d = tmod(days_since_ad1(year) + tdiv(sec, DAY) + 1, 7)
    return d if d >= 0 else d + 7


def sec_in_year(y, m, d, tod=0):
    return (BEFORE[m - 1] + d - 1 + (m > 2 and leap(y))) * DAY + tod


def check_result(sec):
    if sec >= SMAX or sec < SMIN:
        raise Arith("year range")


def check_mul(a, b):
    if b > tdiv(I64MAX, a) or b < tdiv(I64MIN, a):
        raise Arith("year range")


def sum_overflow(a, b):
    return (b > 0 and a > I64MAX - b) or (b < 0 and a < I64MIN - b)


# UTC-only instances: a DateTime is its seconds since 0001-01-01.
def of_utc(y, m, d, tod=0):
    return days_since_ad1(y) * DAY + sec_in_year(y, m, d, tod)


def fields(sec):
    y, s = to_year_second(sec)
    m, d = get_date(y, s)
    return y, m, d, tmod(s, DAY)


def add_years(sec, n):
    y, m, d, tod = fields(sec)
    if (n > 0 and y > i64(MAX_YEAR - n)) or (n < 0 and y < i64(MIN_YEAR - n)):
        raise Arith("year range")
    if leap(y) and (m, d) == (2, 29) and not leap(y + n):
        d -= 1
    return of_utc(y + n, m, d, tod)


def add_months(sec, n, clamp=True):
    y, m, d, tod = fields(sec)
    if sum_overflow(m, n):
        raise Arith("year range")
    ya, ma = y + tdiv(m + n, 12), tmod(m + n, 12)
    if ma < 1:
        ya, ma = ya - 1, ma + 12
    days = MONTH[ma] + (leap(ya) and ma == 2)
    if ya > MAX_YEAR or ya < MIN_YEAR:
        raise Arith("year range")
    return of_utc(ya, ma, min(d, days) if clamp else d, tod)


def add_days(sec, n):
    check_mul(DAY, n)
    if sum_overflow(sec, n * DAY):
        raise Arith("year range")
    s = sec + n * DAY
    to_year_second(s)
    check_result(s)
    return s


def add_seconds(sec, n):
    if sum_overflow(sec, n):
        raise Arith("year range")
    i64(sec + n - UNIX_AD1)
    check_result(sec + n)
    return sec + n


def add_duration(sec, ns, rsec, rns):
    if (rsec > 0 and sec > i64(MAX_UTC - rsec)) or (rsec < 0 and sec < i64(MIN_UTC - rsec)):
        raise Arith("year range")
    s, n = i64(sec + rsec), ns + rns
    if n >= 10**9:
        s, n = s + 1, n - 10**9
    check_result(s)
    return s, n


def oracle_days(y, m, d):
    """Days since 0001-01-01, March-based years (independent of the port)."""
    y -= m <= 2
    era = y // 400
    yoe = y - era * 400
    doe = yoe * 365 + yoe // 4 - yoe // 100 + (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    return era * 146097 + doe - 306


def oracle_leap(y):
    return oracle_days(y + 1, 1, 1) - oracle_days(y, 1, 1) == 366


def raises(fn, *a):
    try:
        return None, fn(*a)
    except Arith as e:
        return e, None


def check_calendar():
    years = set(range(-1200, 1201)) | set(range(1890, 2110)) | {MIN_YEAR, MIN_YEAR + 1, MAX_YEAR - 1, MAX_YEAR, -400000, 400000}
    bad = [y for y in years if days_since_ad1(y) != oracle_days(y, 1, 1) or leap(y) != oracle_leap(y)]
    expect(not bad, "time leap year and daysSinceAD1", f"{len(years)} years including both limits" if not bad else str(bad[:5]))

    def split_ok(y, **kw):
        a, b = oracle_days(y, 1, 1) * DAY, oracle_days(y + 1, 1, 1) * DAY - 1
        return to_year_second(a, **kw) == (y, 0) and to_year_second(b, **kw) == (y, b - a)
    bad = [y for y in years if not split_ok(y)]
    expect(not bad, "time toYearAndSecond at every year edge", str(bad[:5]) if bad else "")
    expect(any(not split_ok(y, century_fix=False) for y in years), "time control: no 400-year correction", "year edge check fails")

    n, bad = 0, []
    for y in list(range(-8, 9)) + [1600, 1700, 1900, 2000, 2024, 2100, MIN_YEAR, MAX_YEAR]:
        for m in range(1, 13):
            for d in range(1, MONTH[m] + (m == 2 and oracle_leap(y)) + 1):
                n += 1
                sec = of_utc(y, m, d, 86399)
                dow = (oracle_days(y, m, d) + 1) % 7
                if sec != oracle_days(y, m, d) * DAY + 86399 or fields(sec) != (y, m, d, 86399) or day_of_week(*to_year_second(sec)) != dow:
                    bad.append((y, m, d))
    for o in range(1, 3652059, 997):
        x = datetime.date.fromordinal(o)
        if fields((o - 1) * DAY)[:3] != (x.year, x.month, x.day) or day_of_week(*to_year_second((o - 1) * DAY)) != x.isoweekday() % 7:
            bad.append(x)
    expect(not bad, "time date <-> seconds and day of week", f"{n} dates round-trip, datetime agrees" if not bad else str(bad[:5]))
    expect(SMIN == oracle_days(MIN_YEAR, 1, 1) * DAY and SMAX == oracle_days(MAX_YEAR + 1, 1, 1) * DAY, "time range constants")


def check_overflow():
    first, last = SMIN, SMAX - 1
    extremes = [0, 1, -1, 12, -12, 13, -13, 400, 10**9, -10**9, 2 * 10**9, 12 * 10**10, 10**11, 10**14, -10**14, 10**17,
                -10**17, I64MAX, I64MAX - 1, I64MIN, I64MIN + 1, tdiv(I64MAX, DAY), tdiv(I64MAX, DAY) + 1, tdiv(I64MIN, DAY)]
    starts = [first, last, 0, UNIX_AD1, of_utc(2024, 2, 29, 5), of_utc(-4, 2, 29), of_utc(2023, 1, 31), of_utc(2024, 12, 31, 86399)]
    bad, n = [], 0
    for s in starts:
        y, m, d, tod = fields(s)
        for k in extremes + list(range(-60, 61)):
            total = y * 12 + m - 1 + k
            wy, wm = total // 12, total % 12 + 1
            want_m = (oracle_days(wy, wm, min(d, MONTH[wm] + (wm == 2 and oracle_leap(wy)))) * DAY + tod) if MIN_YEAR <= wy <= MAX_YEAR else None
            wy = y + k
            want_y = (oracle_days(wy, m, 28 if (m, d) == (2, 29) and not oracle_leap(wy) else d) * DAY + tod) if MIN_YEAR <= wy <= MAX_YEAR else None
            for name, fn, want in (("addMonths", add_months, want_m), ("addYears", add_years, want_y),
                                   ("addDays", add_days, s + k * DAY), ("addSeconds", add_seconds, s + k)):
                n += 1
                if want is not None and not first <= want <= last:
                    want = None
                if raises(fn, s, k)[1] != want:
                    bad.append((name, fields(s), k))
            for ns in (0, 1, 999999999):
                w, wn = divmod((s + k) * 10**9 + 999999999 + ns, 10**9)
                got = raises(add_duration, s, 999999999, k, ns)[1]
                n += 1
                if got != ((w, wn) if first <= w <= last else None):
                    bad.append(("+", fields(s), k, ns))
    expect(not bad, "time add* and + never wrap or leave the year range", f"{n} cases" if not bad else str(bad[:4]))
    jan31 = of_utc(2023, 1, 31)
    expect(add_months(jan31, 1, clamp=False) != of_utc(2023, 2, 28), "time control: addMonths without day clamp", "2023-01-31 + 1 month leaves February")

    # MonoTime (mono_time.cj:52, :65) on a small Duration range [-8, 7].
    lo, hi = -8, 7
    ok = all((((r > hi - d) or (r < -d)) == (not 0 <= d + r <= hi)) and (((d - hi > r) or (d < r)) == (not 0 <= d - r <= hi))
             for d in range(hi + 1) for r in range(lo, hi + 1))
    expect(ok, "time MonoTime +/- range guards", "exact on the whole reduced range")


# Zones: base offset, then (transition epoch second, offset).
def lookup(zone, t):
    off, start = zone[0], I64MIN
    for at, o in zone[1]:
        if t < at:
            return off, start, at
        off, start = o, at
    return off, start, I64MAX


def of_unchecked(zone, unix, fixed=False):
    """date_time.cj:957. Returns the UTC epoch second chosen for wall time unix."""
    off, start, end = lookup(zone, unix)
    pre = off if start == I64MIN else lookup(zone, start - 1)[0]
    if unix - off < start and unix - pre >= start:
        return unix - pre
    if fixed:
        if unix - pre < start:
            return unix - pre
    elif (unix - off >= start and unix - pre < start) or (unix - pre < start and pre < off):
        return unix - pre
    nxt = lookup(zone, end)[0]
    if unix - off >= end and unix - nxt < end:
        return unix - off
    if (unix - off >= end and off > nxt) or (unix - nxt >= end and off < nxt):
        return unix - nxt
    return unix - off


def zone_errors(zone, fixed):
    errors = []
    offs = {zone[0]} | {o for _, o in zone[1]}
    prev = zone[0]
    for at, new in zone[1]:
        for unix in range(at - 27 * 3600, at + 27 * 3600, 900):
            valid = sorted(unix - o for o in offs if lookup(zone, unix - o)[0] == o)
            want = valid[0] if valid else unix - prev      # overlap: earlier instant; gap: shift forward
            got = of_unchecked(zone, unix, fixed)
            if got != want:
                errors.append((unix, got - want, prev, new, at))
        prev = new
    return errors


def last_sunday(y, m):
    d = calendar.monthrange(y, m)[1]
    return d - datetime.date(y, m, d).isoweekday() % 7


def epoch(y, m, d, sec=0):
    return (oracle_days(y, m, d) - oracle_days(1970, 1, 1)) * DAY + sec


def rule_second(year, mon, week, day, at, off):
    """transToSecOfYear, MonthNthDayOfWeek (timezone.cj:828)."""
    before = BEFORE[mon - 1] + (leap(year) and mon > 2)
    n = year - 1
    first = (n + n // 4 - n // 100 + n // 400 + before + 1) % 7
    dom = 7 * (week - 1) + day - first + (7 if day < first else 0)
    if dom + 1 > MONTH[mon] + (mon == 2 and leap(year)):
        dom -= 7
    return (before + dom) * DAY + at - off


def check_zones():
    bad = 0
    for y in range(1970, 2401):
        base = epoch(y, 1, 1)
        for m in range(1, 13):
            bad += base + rule_second(y, m, 5, 0, 7200, 3600) != epoch(y, m, last_sunday(y, m), 3600)
        want = [d for d in range(8, 15) if datetime.date(y, 3, d).isoweekday() == 7][0]
        bad += base + rule_second(y, 3, 2, 0, 7200, -18000) != epoch(y, 3, want, 25200)
    expect(not bad, "time POSIX TZ rule transitions", "last and nth Sunday, 1970..2400")

    h = 3600
    t1, t2 = epoch(2026, 3, 29, h), epoch(2026, 10, 25, h)
    zones = {}
    for off in range(-12, 15):
        for delta in (h, h // 2, -h, 2 * h):
            zones[(off, delta)] = (off * h, ((t1, off * h + delta), (t2, off * h)))
    fixed_bad = {k: e for k, z in zones.items() if (e := zone_errors(z, True))}
    expect(not fixed_bad, "time ofUnchecked fix `unix - preOffset < start`", f"{len(zones)} zones, every wall time resolved" if not fixed_bad else str(list(fixed_bad.items())[:1]))
    errs = [(k, e) for k, z in zones.items() for e in zone_errors(z, False)]
    shape = all(prev > new and unix - prev < at and unix - new < at <= unix and shift == prev - new for _, (unix, shift, prev, new, at) in errs)
    berlin = (h, ((t1, 2 * h), (t2, h)))
    wall = epoch(2026, 10, 25, h + 1800)
    got = of_unchecked(berlin, wall)
    shown = got + lookup(berlin, got)[0]
    if errs and shape and shown == wall + h:
        report("FIND", "time ofUnchecked (date_time.cj:980)",
               f"wall times just before a fall-back east of UTC resolve one step late; {len(errs)} cases in "
               f"{len({k for k, _ in errs})}/{len(zones)} zones, all with preOffset > offset and both candidates before `start`. "
               "Europe/Berlin 2026-10-25T01:30 becomes 02:30+02:00")
    else:
        report("FAIL", "time ofUnchecked", f"defect shape changed: {len(errs)} errors, shape={shape}")
    west = [k for k, _ in errs if k[0] < -2]
    expect(not west, "time ofUnchecked for zones west of UTC-2", "no wrong wall time")


# --------------------------------------------------------------- real TLC --
def run_tlc():
    java = os.environ.get("JAVA") or shutil.which("java")
    jar = os.environ.get("TLA2TOOLS_JAR") or "/usr/local/lib/tla2tools.jar"
    if not java or not os.path.isfile(jar):
        return report("FAIL", "TLC", "needs JAVA and TLA2TOOLS_JAR")
    runs = [
        ("NetSocketLifecycle", {}, None, None),
        ("NetSocketLifecycle", {}, "CloseCancelsSessions", "CloseCancelsSessions"),
        ("NetSocketLifecycle", {"RecheckAfterPublish": "TRUE"}, "CloseCancelsSessions", None),
        ("NetSocketLifecycle", {"CloserHoldsRef": "FALSE"}, None, "NoUseAfterDispose"),
        ("NetSocketLifecycle", {"ExclusiveFlags": "FALSE"}, None, "OneReaderOneWriter"),
        ("ProcessLifecycle", {}, None, None),
        ("ProcessLifecycle", {}, "NeverKillStranger", "NeverKillStranger"),
        ("ProcessLifecycle", {"TerminateLocked": "TRUE"}, "NeverKillStranger", None),
        ("ProcessLifecycle", {}, "NeverReadStranger", "NeverReadStranger"),
        ("ProcessLifecycle", {}, "ReaderGetsAllOutput", "ReaderGetsAllOutput"),
        ("ProcessLifecycle", {"ReaderHoldsStream": "TRUE"}, "NeverReadStranger ReaderGetsAllOutput", None),
        ("ProcessLifecycle", {"WaitMutex": "FALSE"}, None, "WaitersAgree"),
        ("ProcessLifecycle", {"StreamMutex": "FALSE"}, None, "CloseOnce"),
    ]
    for mod, flips, extra, want in runs:
        cfg = (HERE / f"{mod}.cfg").read_text()
        for k, v in flips.items():
            cfg = re.sub(rf"{k} = \w+", f"{k} = {v}", cfg)
        if extra:
            cfg += "INVARIANTS " + extra + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(HERE / f"{mod}.tla", tmp)
            Path(tmp, f"{mod}.cfg").write_text(cfg)
            p = subprocess.run([java, "-XX:+UseParallelGC", "-cp", jar, "tlc2.TLC", "-workers", "1",
                                "-metadir", os.path.join(tmp, "meta"), mod], cwd=tmp, text=True, capture_output=True, timeout=300)
        hit = re.search(r"Invariant (\w+) is violated", p.stdout)
        states = re.findall(r"(\d+) distinct states found", p.stdout)
        ok = (p.returncode == 0 and "No error has been found" in p.stdout) if want is None else (p.returncode == 12 and hit and hit.group(1) == want)
        expect(ok, f"TLC {mod} {flips or ''} {extra or ''}".rstrip(),
               f"exit {p.returncode}, {states[-1] if states else '?'} distinct states, " + (f"violates {hit.group(1)}" if hit else "no error"))


def main():
    t0 = time.time()
    check_machine(
        "net", net_model,
        {"CloseCancelsSessions": "socket_holder.cj:378-385 vs :451,:473: close() during lazy creation returns without shutting the new socket down"},
        [({"holds_ref": False}, "NoUseAfterDispose"), ({"exclusive": False}, "OneReaderOneWriter")],
        [({"recheck": True}, ["CloseCancelsSessions"])])
    check_machine(
        "process", proc_model,
        {"NeverKillStranger": "process.cj:327-330: kill() after the alive check without _waitMutex",
         "NeverReadStranger": "process_stream.cj:149-191 vs :173: read() on a recycled descriptor",
         "ReaderGetsAllOutput": "sub_process.cj:200: wait() closes the pipe under an active reader"},
        [({"wait_mutex": False}, "WaitersAgree"), ({"stream_mutex": False}, "CloseOnce")],
        [({"term_locked": True}, ["NeverKillStranger"]), ({"reader_holds": True}, ["NeverReadStranger", "ReaderGetsAllOutput"])])
    check_calendar()
    check_overflow()
    check_zones()
    if "--tlc" in sys.argv[1:]:
        run_tlc()
    print("summary: " + ", ".join(f"{k}={v}" for k, v in RESULTS.items()) + f", {time.time() - t0:.1f}s")
    return 1 if RESULTS["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
