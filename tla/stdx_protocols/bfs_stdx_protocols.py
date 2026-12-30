#!/usr/bin/env python3
"""Exhaustive checker for the HPACK and WebSocket parsers of cangjie-stdx.

Part 1 mirrors HpackDynamicTable.tla and WebSocketFrameState.tla and explores
every reachable state (same constants as the .cfg files, same state counts as
TLC). Part 2 runs bounded exhaustive tests of direct ports of decodeIntAt,
decodeHuffmanRange, Utf8Validator, HeaderTable, Encoder.encodeTo and the close
status checks, against independent references.

[FIND] lines are deviations of the audited HEAD (1d65f0de); they are expected
results and do not fail the run. Exit code: 0 all checks pass, 1 otherwise.
"""
import argparse
import itertools
import json
import re
import sys
from collections import deque, namedtuple
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTTP = "src/stdx/net/http/"
I64_MAX = 2 ** 63 - 1


class Failure(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Failure(msg)


# ======================= model 1: HpackDynamicTable =======================
HS = namedtuple("HS", "ring cap inserted evicted currentSize maxSize nextId "
                      "table refMax acked needUpdate atStart lastInsert "
                      "status rfcError")
OVERHEAD, FIRST_DYN, EMPTY = 32, 62, (0, 0)          # entries are (id, pl)


def h_init(c):
    return HS((EMPTY,) * c.InitRing, c.InitRing, 0, 0, 0,
              c.InitialMax if c.LimitWaitsForAck else c.Limit, 1, (),
              c.InitialMax, False, False, True, "none", "ok", False)


def h_reduce(x, c, lim):
    ring, ev, sz = list(x.ring), x.evicted, x.currentSize
    while sz > lim and ev < x.inserted:
        s = ev % x.cap
        sz -= ring[s][1] + (OVERHEAD if c.ChargeOverhead else 0)
        ring[s] = EMPTY
        ev += 1
    return ring, ev, sz


def h_trim(t, lim):
    while t and sum(e[1] + OVERHEAD for e in t) > lim:
        t = t[:-1]
    return t


def h_impl_ok(x, c, i):
    n = x.inserted - x.evicted
    d = i - FIRST_DYN
    return 0 < i < FIRST_DYN or (d >= 0 and (d < n if c.StrictIndexBound
                                             else d <= n))


def h_ref_ok(x, i):
    return 1 <= i <= FIRST_DYN - 1 + len(x.table)


def h_indexes(c):
    return [0, 1, 61] + list(range(FIRST_DYN, FIRST_DYN + c.MaxInserts + 1))


def h_reject(x, rfc):
    return x._replace(status="error", rfcError=rfc, lastInsert="none")


def h_insert(x, c, p):
    e, sz = (x.nextId, p), p + OVERHEAD
    ref = () if sz > x.refMax else (e,) + h_trim(x.table, x.refMax - sz)
    x2 = x._replace(nextId=x.nextId + 1, table=ref, atStart=False,
                    rfcError=x.needUpdate)
    if sz > x.maxSize:
        ring, ev, size = (h_reduce(x, c, 0) if c.OversizedClears
                          else (x.ring, x.evicted, x.currentSize))
        return x2._replace(ring=tuple(ring), evicted=ev, currentSize=size,
                           lastInsert="oversized")
    ring, ev, size = (h_reduce(x, c, x.maxSize - sz) if c.EvictBeforeInsert
                      else (list(x.ring), x.evicted, x.currentSize))
    cap = x.cap
    if x.inserted - ev == cap:                       # growRing
        new = [EMPTY] * (2 * cap)
        if c.RehashOnGrow:
            for o in range(ev, x.inserted):
                new[o % (2 * cap)] = ring[o % cap]
        else:
            new[:cap] = ring
        ring, cap = new, 2 * cap
    ring[x.inserted % cap] = e
    return x2._replace(ring=tuple(ring), cap=cap, evicted=ev,
                       inserted=x.inserted + 1, currentSize=size + sz,
                       lastInsert="stored")


def h_next(x, c):
    if x.status != "ok":
        return
    missing = c.UpdateRequiredAfterAck and x.needUpdate
    if x.nextId <= c.MaxInserts:
        for p in c.Payloads:
            yield ("Insert", p), (h_reject(x, True) if missing
                                  else h_insert(x, c, p))
    for i in h_indexes(c):
        bad = x.needUpdate or not h_ref_ok(x, i)
        if missing or not h_impl_ok(x, c, i):
            yield ("Indexed", i), h_reject(x, bad)
        else:
            yield ("Indexed", i), x._replace(atStart=False, lastInsert="none",
                                             rfcError=bad)
    impl_lim = (c.InitialMax if c.LimitWaitsForAck and not x.acked
                else c.Limit)
    rfc_lim = c.Limit if x.acked else c.InitialMax
    for v in c.SizeUpdates:
        bad = not x.atStart or v > rfc_lim
        if not x.atStart or (c.BoundSizeUpdate and v > impl_lim):
            yield ("SizeUpdate", v), h_reject(x, bad)
            continue
        ring, ev, size = (h_reduce(x, c, v)
                          if v < x.maxSize and c.EvictOnShrink
                          else (x.ring, x.evicted, x.currentSize))
        yield ("SizeUpdate", v), x._replace(
            ring=tuple(ring), evicted=ev, currentSize=size, maxSize=v,
            table=h_trim(x.table, v), refMax=v, needUpdate=False,
            rfcError=bad, lastInsert="none")
    if not x.atStart:
        yield ("EndBlock",), x._replace(atStart=True, lastInsert="none")
    elif not x.acked:
        yield ("ReceiveAck",), x._replace(
            acked=True, needUpdate=c.Limit < x.refMax, lastInsert="none")


def h_type_ok(x, c):
    return (x.cap in (c.InitRing, 2 * c.InitRing, 4 * c.InitRing)
            and len(x.ring) == x.cap and 0 <= x.evicted <= x.inserted
            and x.inserted - x.evicted <= x.cap)


def h_accounting(x, c):
    live = [x.ring[o % x.cap] for o in range(x.evicted, x.inserted)]
    return x.currentSize == sum(e[1] for e in live) + OVERHEAD * len(live)


def h_valid_index(x, c):
    if x.status != "ok":
        return True
    n = x.inserted - x.evicted
    for i in h_indexes(c):
        if h_impl_ok(x, c, i) != h_ref_ok(x, i):
            return False
        d = i - FIRST_DYN
        if 0 <= d < n and (x.ring[(x.inserted - 1 - d) % x.cap][0]
                           != x.table[d][0]):
            return False
    return True


def h_oversized(x, c):
    n = x.inserted - x.evicted
    if x.lastInsert == "oversized":
        return n == 0 and x.currentSize == 0
    if x.lastInsert == "stored":
        return n > 0 and (x.ring[(x.inserted - 1) % x.cap][0] == x.nextId - 1)
    return True


HPACK = dict(
    name="HpackDynamicTable", state=HS, init=h_init, next=h_next, distinct=3277,
    actions=("Insert", "Indexed", "SizeUpdate", "EndBlock", "ReceiveAck"),
    invariants={
        "TypeOK": h_type_ok,
        "TableBytesWithinMaxSize":
            lambda x, c: 0 <= x.currentSize <= x.maxSize,
        "EntrySizeAccountingExact": h_accounting,
        "ValidIndexInBounds": h_valid_index,
        "OversizedEntryClearsTable": h_oversized,
        "AcceptsExactlyRfc":
            lambda x, c: (x.status == "error") == x.rfcError,
    },
    witnesses={
        "ring grown": lambda x: x.cap > 2,
        "ring wrapped with live entries":
            lambda x: x.inserted > x.cap and x.inserted > x.evicted,
        "eviction by insert":
            lambda x: x.lastInsert == "stored" and x.evicted > 0,
        "oversized insert emptied a used table":
            lambda x: x.lastInsert == "oversized" and x.evicted > 0,
        "table exactly full":
            lambda x: x.currentSize == x.maxSize > 0,
        "size update to 0 emptied the table":
            lambda x: x.maxSize == 0 and x.evicted > 0,
        "table reused after size 0 and back":
            lambda x: x.lastInsert == "stored" and x.evicted == x.inserted - 1,
        "conformant update after ACK":
            lambda x: x.acked and not x.needUpdate and x.maxSize <= 100,
        "missing update rejected":
            lambda x: x.status == "error" and x.needUpdate,
    },
    controls={
        "EvictBeforeInsert": "TableBytesWithinMaxSize",
        "OversizedClears": "OversizedEntryClearsTable",
        "EvictOnShrink": "TableBytesWithinMaxSize",
        "ChargeOverhead": "EntrySizeAccountingExact",
        "StrictIndexBound": "ValidIndexInBounds",
        "RehashOnGrow": "ValidIndexInBounds",
        "BoundSizeUpdate": "AcceptsExactlyRfc",
    },
    head={
        "LimitWaitsForAck": ("HPACK-1", ("AcceptsExactlyRfc",)),
        "UpdateRequiredAfterAck": ("HPACK-2", ("AcceptsExactlyRfc",)),
    })

# ====================== model 2: WebSocketFrameState ======================
WS = namedtuple("WS", "phase frag inText utf8 msgKind msg peerClosed "
                      "sentClose closes writing lastRead lastSent fail")
FR = namedtuple("FR", "type fin pl enc len body")
LR = namedtuple("LR", "type fin prev after enc len text msg")
CONTROL = ("CLOSE", "PING", "PONG")
FRESH = (True, 0, 0x80, 0xBF)                         # ok, remaining, lo, hi
NOREAD = LR("none", True, "NONE", False, "min", "ok", False, ())
NOSENT, NOFAIL = ("none", False, "ok"), ("none", False, ())


def feed(v, b, constrain=True):
    """Port of Utf8Validator.feed (websocket_utf8.cj)."""
    ok, rem, lo, hi = v
    if rem > 0:
        return ((False, rem, lo, hi) if b < lo or b > hi
                else (True, rem - 1, 0x80, 0xBF))
    if b <= 0x7F:
        return v
    if 0xC2 <= b <= 0xDF:
        new = (True, 1, lo, hi)
    elif b == 0xE0:
        new = (True, 2, 0xA0, hi)
    elif 0xE1 <= b <= 0xEC or b in (0xEE, 0xEF):
        new = (True, 2, lo, hi)
    elif b == 0xED:
        new = (True, 2, lo, 0x9F)
    elif b == 0xF0:
        new = (True, 3, 0x90, hi)
    elif 0xF1 <= b <= 0xF3:
        new = (True, 3, lo, hi)
    elif b == 0xF4:
        new = (True, 3, lo, 0x8F)
    else:
        return (False, rem, lo, hi)
    return new if constrain else (True, new[1], 0x80, 0xBF)


def feed_all(v, data, constrain=True):
    for b in data:
        if not v[0]:
            break
        v = feed(v, b, constrain)
    return v


def valid_utf8(data):
    try:
        bytes(data).decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def valid_prefix(data):
    return any(valid_utf8(tuple(data) + t) for n in range(4)
               for t in itertools.product((0x80, 0xA0), repeat=n))


def w_frames(c):
    pls = [()] + [(b,) for b in c.Bytes]
    out = [FR(t, f, p, "min", "ok", "ok") for t in ("TEXT", "CONT")
           for f in (True, False) for p in pls]
    out += [FR("BINARY", f, (), "min", "ok", "ok") for f in (True, False)]
    out += [FR(t, f, (), "min", n, "ok") for t in CONTROL
            for f in (True, False) for n in ("ok", "big")]
    out.append(FR("PING", True, (), "nonmin", "ok", "ok"))
    out += [FR("CLOSE", True, (), "min", "ok", b)
            for b in ("one", "badcode", "badutf8")]
    out.append(FR("BAD", True, (), "min", "ok", "ok"))
    return out


def w_init(c):
    return WS("open", False, False, FRESH, "NONE", (), False, False, 0, False,
              NOREAD, NOSENT, NOFAIL)


def w_read(x, c, f):
    text = f.type == "TEXT" or (f.type == "CONT" and x.inText)
    ctl = f.type in CONTROL
    full = f.pl if f.type == "TEXT" else x.msg + f.pl
    if (len(full) > c.MaxMsg) if text else f.pl:
        return None
    v = FRESH
    if text:
        start = (FRESH if f.type == "TEXT" or not c.KeepValidatorState
                 else x.utf8)
        v = feed_all(start, f.pl, c.ConstrainFirstContinuation)
    why = "none"
    if f.type == "BAD":
        why = "malformed"
    elif c.RequireMinimalLength and f.enc != "min":
        why = "length"
    elif c.BoundControlLength and ctl and f.len == "big":
        why = "controlLength"
    elif c.RejectFragmentedControl and ctl and not f.fin:
        why = "controlFragment"
    elif c.CheckContinuation and f.type == "CONT" and not x.frag:
        why = "continuation"
    elif c.CheckInterleave and f.type in ("TEXT", "BINARY") and x.frag:
        why = "interleave"
    elif text and not v[0]:
        why = "utf8"
    elif text and c.CheckUtf8Complete and f.fin and v[1] != 0:
        why = "utf8"
    elif f.type == "CLOSE" and f.body != "ok":
        why = "closeBody"
    if why != "none":
        y = x._replace(phase="failing", msg=(), lastRead=NOREAD,
                       fail=(why, f.fin, full if why == "utf8" else ()))
        if c.SingleCloseFrame and x.sentClose:
            return y._replace(lastSent=NOSENT)
        return y._replace(lastSent=("CLOSE", x.sentClose, "ok"),
                          closes=x.closes + 1, sentClose=True)
    y = x._replace(
        peerClosed=x.peerClosed or f.type == "CLOSE", lastSent=NOSENT,
        lastRead=LR(f.type, f.fin, x.msgKind, x.peerClosed, f.enc, f.len,
                    text and f.fin, full if text and f.fin else ()))
    if ctl:
        return y
    in_text = x.inText
    if f.type == "TEXT":
        in_text = not f.fin
    elif f.type == "CONT" and f.fin:
        in_text = False
    kind = ("NONE" if f.fin else f.type if f.type != "CONT" else x.msgKind)
    return y._replace(
        frag=not f.fin, inText=in_text, msgKind=kind,
        utf8=x.utf8 if not text else FRESH if f.fin else v,
        msg=full if text and not f.fin else ())


def w_next(x, c):
    if x.phase == "open" and not (c.StopReadAfterClose and x.peerClosed):
        for f in w_frames(c):
            y = w_read(x, c, f)
            if y is not None:
                yield ("ReadStep",) + tuple(f), y
    if x.phase == "failing":
        yield ("FinishFail",), x._replace(phase="closed")
    if x.phase == "closed":
        return
    y = x._replace(lastRead=NOREAD)
    if x.phase == "open":
        yield ("AppCloseConn",), y._replace(phase="closed", lastSent=NOSENT)
    if x.closes < 2 and not (c.SingleCloseFrame and x.sentClose):
        for b in ("ok", "reserved"):
            if b == "ok" or not c.ValidateSentClose:
                yield ("AppWriteClose", b), y._replace(
                    closes=x.closes + 1, sentClose=True,
                    lastSent=("CLOSE", x.sentClose, b))
    if not x.writing and not x.sentClose:
        yield ("WriteFirst",), y._replace(
            writing=True, lastSent=("TEXT", x.sentClose, "ok"))
    if x.writing:
        yield ("WriteLast",), y._replace(
            writing=False,
            lastSent=(NOSENT if c.RecheckCloseInWrite and x.sentClose
                      else ("CONT", x.sentClose, "ok")))


def w_interleave(x, c):
    r = x.lastRead
    if r.type in ("TEXT", "BINARY") and r.prev != "NONE":
        return False
    if r.type == "CONT" and r.prev == "NONE":
        return False
    return x.phase != "open" or x.frag == (x.msgKind != "NONE")


def w_close(x, c):
    return (not x.lastRead.after and x.closes <= 1
            and not (x.lastSent[0] in ("TEXT", "CONT") and x.lastSent[1])
            and (x.fail[0] == "none" or (x.closes >= 1 and x.phase != "open")))


def w_utf8(x, c):
    return ((not x.lastRead.text or valid_utf8(x.lastRead.msg))
            and (x.phase != "open" or not x.inText or valid_prefix(x.msg)))


WEBSOCKET = dict(
    name="WebSocketFrameState", state=WS, init=w_init, next=w_next,
    distinct=8769,
    actions=("ReadStep", "FinishFail", "AppCloseConn", "AppWriteClose",
             "WriteFirst", "WriteLast"),
    invariants={
        "TypeOK": lambda x, c: (0 <= x.closes <= 3 and 0 <= x.utf8[1] <= 3
                                and x.sentClose == (x.closes > 0)),
        "NoInterleavedDataFragments": w_interleave,
        "ControlFramesNeverFragmented":
            lambda x, c: x.lastRead.type not in CONTROL
            or (x.lastRead.fin and x.lastRead.len == "ok"),
        "CloseHandshakeTerminatesCleanly": w_close,
        "InvalidUtf8Rejected": w_utf8,
        "ValidUtf8Accepted":
            lambda x, c: x.fail[0] != "utf8" or not valid_prefix(x.fail[2])
            or (x.fail[1] and not valid_utf8(x.fail[2])),
        "PayloadLengthMinimal": lambda x, c: x.lastRead.enc == "min",
        "SentCloseWellFormed":
            lambda x, c: x.lastSent[0] != "CLOSE" or x.lastSent[2] == "ok",
    },
    witnesses={
        "PING delivered inside a fragmented TEXT message":
            lambda x: x.lastRead.type == "PING" and x.lastRead.prev == "TEXT",
        "3-byte character split over fragments":
            lambda x: x.lastRead.text and x.lastRead.msg[:1] == (0xE0,)
            and x.lastRead.type == "CONT",
        "4-byte character split over fragments":
            lambda x: x.lastRead.text and x.lastRead.msg[:1] == (0xF4,),
        "truncated character rejected at FIN":
            lambda x: x.fail[0] == "utf8" and x.fail[1]
            and valid_prefix(x.fail[2]),
        "interleaved data frame rejected": lambda x: x.fail[0] == "interleave",
        "stray continuation rejected": lambda x: x.fail[0] == "continuation",
        "fragmented control frame rejected":
            lambda x: x.fail[0] == "controlFragment",
        "Close handshake completed in both directions":
            lambda x: x.peerClosed and x.sentClose and x.phase == "closed",
        "Close sent between two fragments being written":
            lambda x: x.writing and x.sentClose,
    },
    controls={
        "RejectFragmentedControl": "ControlFramesNeverFragmented",
        "BoundControlLength": "ControlFramesNeverFragmented",
        "CheckContinuation": "NoInterleavedDataFragments",
        "CheckInterleave": "NoInterleavedDataFragments",
        "KeepValidatorState": "InvalidUtf8Rejected",
        "ConstrainFirstContinuation": "InvalidUtf8Rejected",
        "CheckUtf8Complete": "InvalidUtf8Rejected",
        "RecheckCloseInWrite": "CloseHandshakeTerminatesCleanly",
    },
    head={
        "RequireMinimalLength": ("WS-1", ("PayloadLengthMinimal",)),
        "StopReadAfterClose": ("WS-2", ("CloseHandshakeTerminatesCleanly",)),
        "ValidateSentClose": ("WS-3", ("SentCloseWellFormed",)),
        "SingleCloseFrame": ("WS-4", ("CloseHandshakeTerminatesCleanly",)),
    })
MODELS = (HPACK, WEBSOCKET)


# ============================== model checker ==============================
def parse_cfg(name):
    text = (HERE / (name + ".cfg")).read_text(encoding="utf-8")
    consts = {}
    for key, val in re.findall(r"^\s+(\w+)\s*=\s*(.+?)\s*$", text, re.M):
        if val in ("TRUE", "FALSE"):
            consts[key] = val == "TRUE"
        elif val.startswith("{"):
            consts[key] = tuple(int(v) for v in val.strip("{}").split(","))
        else:
            consts[key] = int(val)
    return consts, re.findall(r"^INVARIANT\s+(\w+)", text, re.M)


def config(model, off=()):
    consts = dict(parse_cfg(model["name"])[0])
    for flag in off:
        need(consts.get(flag) is True, "%s: not a TRUE flag" % flag)
        consts[flag] = False
    return namedtuple("C", consts)(**consts)


def bfs(model, c, only=None):
    """Explore all states; return (parents, first violation or None)."""
    invs = [(n, f) for n, f in model["invariants"].items()
            if only is None or n in only]
    x0 = model["init"](c)
    parent, queue, taken = {x0: None}, deque([x0]), set()
    while queue:
        x = queue.popleft()
        for name, inv in invs:
            if not inv(x, c):
                return parent, taken, (name, x)
        for label, y in model["next"](x, c):
            taken.add(label[0])
            if y not in parent:
                parent[y] = (x, label)
                queue.append(y)
    return parent, taken, None


def trace(parent, x):
    steps = []
    while parent[x] is not None:
        x, label = parent[x]
        name = label[0]
        if name == "ReadStep":
            f = FR(*label[1:])
            extra = [] if f.type == "BAD" else ["fin=%d" % f.fin]
            extra += ["payload=" + bytes(f.pl).hex()] if f.pl else []
            extra += ["length=" + f.enc] if f.enc != "min" else []
            extra += ["length>125"] if f.len == "big" else []
            extra += ["body=" + f.body] if f.body != "ok" else []
            steps.append("read %s(%s)" % (f.type, ",".join(extra)))
        else:
            steps.append("%s(%s)" % (name, ",".join(map(str, label[1:]))))
    return " -> ".join(reversed(steps))


def check_identifiers(model):
    name = model["name"]
    tla = (HERE / (name + ".tla")).read_text(encoding="utf-8")
    body = re.sub(r"\(\*.*?\*\)", "", tla, flags=re.S)
    need(re.search(r"^-+ MODULE %s -+$" % name, tla, re.M), name + ": header")

    def names(keyword):
        m = re.search(r"^%s\s+(.*?)\n\s*\n" % keyword, body, re.M | re.S)
        return re.findall(r"\w+", m.group(1))
    defs = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", body, re.M))
    consts, cfg_invs = parse_cfg(name)
    need(set(names("CONSTANTS")) == set(consts),
         "%s: CONSTANTS differ between .tla and .cfg" % name)
    need(tuple(names("VARIABLES")) == model["state"]._fields,
         "%s: VARIABLES differ from the Python state" % name)
    need(cfg_invs == list(model["invariants"]),
         "%s: invariants differ between .cfg and Python" % name)
    for ident in list(model["invariants"]) + list(model["actions"]) + [
            "Init", "Next", "Spec"]:
        need(ident in defs, "%s: %s not defined in .tla" % (name, ident))
    nxt = re.search(r"^Next ==\n(.*?)\n\n", body, re.M | re.S).group(1)
    need(set(re.findall(r"(\w+)(?:\(\w+\))?$", nxt, re.M))
         == set(model["actions"]), "%s: Next actions differ" % name)
    flags = {k for k, v in consts.items() if v is True}
    need(flags == set(model["controls"]) | set(model["head"]),
         "%s: a flag has no control or FIND" % name)
    print("[PASS] %s: .tla/.cfg/python identifiers agree (%d constants, "
          "%d variables, %d invariants, %d actions)" % (
              name, len(consts), len(model["state"]._fields), len(cfg_invs),
              len(model["actions"])))


def check_model(model):
    name = model["name"]
    parent, taken, bad = bfs(model, config(model))
    if bad:
        raise Failure("%s: fixed protocol violates %s: %s" % (
            name, bad[0], trace(parent, bad[1])))
    need(taken == set(model["actions"]), "%s: action never taken" % name)
    need(len(parent) == model["distinct"], "%s: %d states, TLC has %d" % (
        name, len(parent), model["distinct"]))
    print("[PASS] %s: fixed protocol, %d distinct states, %d invariants" % (
        name, len(parent), len(model["invariants"])))
    for what, pred in model["witnesses"].items():
        need(any(pred(x) for x in parent), "%s: unreachable witness: %s" % (
            name, what))
    print("[PASS] %s: %d coverage witnesses reached" % (
        name, len(model["witnesses"])))
    for flag, inv in model["controls"].items():
        parent, _, bad = bfs(model, config(model, (flag,)))
        need(bad, "%s: control %s=FALSE not detected" % (name, flag))
        parent, _, bad = bfs(model, config(model, (flag,)), (inv,))
        need(bad, "%s: control %s=FALSE misses %s" % (name, flag, inv))
        print("[PASS] control %s=FALSE breaks %s: %s" % (
            flag, inv, trace(parent, bad[1])))
    traces = {}
    for flag, (fid, invs) in model["head"].items():
        parent, _, bad = bfs(model, config(model, (flag,)), invs)
        need(bad, "%s: HEAD flag %s=FALSE not detected" % (name, flag))
        traces[fid] = trace(parent, bad[1])
    # HEAD as it is, minus the deviations reported as FINDs
    off = tuple(model["head"])
    skip = {i for _, invs in model["head"].values() for i in invs}
    if name == "HpackDynamicTable":
        skip.add("ValidIndexInBounds")               # same cause as HPACK-1
    keep = [i for i in model["invariants"] if i not in skip]
    parent, _, bad = bfs(model, config(model, off), keep)
    need(not bad, "%s: HEAD violates %s" % (name, bad and bad[0]))
    print("[PASS] %s: HEAD configuration, %d states, keeps %s" % (
        name, len(parent), ", ".join(keep)))
    return traces


# ======================= ports of the HPACK functions =======================
class Hpack(Exception):
    """HpackException"""


def decode_int(data, n, pos=1):
    """Port of decodeIntAt; data[0] holds the prefix. Checks Int64 bounds."""
    mask = (1 << n) - 1
    value = data[0] & mask
    if value < mask:
        return value, pos
    shift = 0
    while True:
        if pos >= len(data):
            raise Hpack("end")
        t = data[pos]
        pos += 1
        part = t & 0x7F
        if shift >= 63 or part > ((I64_MAX - value) >> shift):
            raise Hpack("overflow")
        value += part << shift
        need(value <= I64_MAX, "decodeIntAt overflows Int64")
        if not t & 0x80:
            return value, pos
        shift += 7


def write_int(value, prefix, n):
    """Port of Encoder.writeInt."""
    mask = (1 << n) - 1
    if value < mask:
        return bytes([prefix | value])
    out, v = [prefix | mask], value - mask
    while v >= 128:
        out.append(0x80 | (v & 0x7F))
        v >>= 7
    return bytes(out + [v])


def check_integers():
    cases = 0
    tails = [t for k in range(1, 5) for t in itertools.product(
        (0x00, 0x01, 0x7E, 0x7F, 0x80, 0x81, 0xFE, 0xFF), repeat=k)]
    for fill in (0x80, 0x81, 0xFF):                  # around the Int64 limit
        for k in range(5, 12):
            tails += [(fill,) * k + (b,) for b in range(256)]
    for n in (4, 5, 6, 7):
        mask = (1 << n) - 1
        for low in range(mask):
            need(decode_int(bytes([low]), n) == (low, 1), "short integer")
        for t in tails:
            cases += 1
            end = next((i for i, b in enumerate(t) if not b & 0x80), None)
            want = None
            if end is not None and end < 9:          # 9 octets hold 63 bits
                want = mask + sum((b & 0x7F) << (7 * i)
                                  for i, b in enumerate(t[:end + 1]))
            try:
                got = decode_int(bytes((mask,) + t), n)
            except Hpack:
                got = None
            if want is None or want > I64_MAX:
                need(got is None, "integer accepted: %r" % (t,))
            else:
                need(got == (want, end + 2), "integer wrong: %r" % (t,))
        for v in ([0, mask - 1, mask, mask + 1, mask + 127, mask + 128, 1337,
                   4096, 2 ** 31, I64_MAX - 1, I64_MAX]):
            enc = write_int(v, 0, n)
            need(decode_int(enc, n) == (v, len(enc)), "integer round trip")
    need(write_int(1337, 0, 5) == bytes([31, 154, 10]), "RFC 7541 C.1.2")
    print("[PASS] decodeIntAt: %d continuation strings x prefix exact or "
          "rejected, no Int64 overflow; writeInt round trips" % cases)


class Node:
    __slots__ = ("sym", "bits", "kids")

    def __init__(self):
        self.sym = self.bits = 0
        self.kids = None


class Huffman:
    """Port of QuickHuffman, loaded from hpack_quick_huffman.cj."""

    def __init__(self, text):
        rows = re.findall(
            r"addChar\(root, (\d+), 0x([0-9a-f_]+)(?:u64)?, (\d+)\)", text)
        self.codes = {int(s): (int(c.replace("_", ""), 16), int(n))
                      for s, c, n in rows}
        need(sorted(self.codes) == list(range(256)) and len(rows) == 256,
             "Huffman: expected symbols 0..255 once each")
        need("addEOS(root, 256, EOS_LSB, EOS_LEN)" in text, "Huffman: EOS")
        need("EOS_LSB: UInt64 = 0x3f_ff_ff_ff" in text
             and "EOS_LEN: UInt64 = 30" in text, "Huffman: EOS constants")
        self.codes[256] = (0x3FFFFFFF, 30)
        self.root = Node()
        for s, (code, n) in self.codes.items():
            self.add_leaf(self.root, s, code << (64 - n), n)
        self.by_code = {(n, c): s for s, (c, n) in self.codes.items()}

    def add_leaf(self, node, sym, msb, n):
        if node.kids is None:
            node.kids = [Node() for _ in range(256)]
        idx = msb >> 56
        if n <= 8:
            for i in range(idx, (idx | ((1 << (8 - n)) - 1)) + 1):
                node.kids[i].bits, node.kids[i].sym = n, sym
            return
        node.kids[idx].bits = 8
        self.add_leaf(node.kids[idx], sym, (msb << 8) & (2 ** 64 - 1), n - 8)

    def lookup(self, buf):
        node, bits = self.root, 0
        while node.kids is not None:
            node = node.kids[buf >> 56]
            buf = (buf << 8) & (2 ** 64 - 1)
            bits += node.bits
        if node.bits == 6 and node.sym == 256:
            raise Hpack("EOS in data")
        return node.sym, bits

    def decode(self, data, limit=-1):
        """Port of Decoder.decodeHuffmanRange."""
        m64, out, buf, n = 2 ** 64 - 1, bytearray(), 0, 0

        def emit(sym, bits):
            if 0 <= limit <= len(out):
                raise Hpack("too long")
            out.append(sym)
            return (buf << bits) & m64, n - bits
        for b in data:
            while n + 8 > 64:
                buf, n = emit(*self.lookup(buf))
            buf |= b << (56 - n)
            n += 8
        while n > 0:
            if buf == 0 and n % 5:
                raise Hpack("zero padding")
            if buf | (m64 >> n) == m64:
                if n > 7:
                    raise Hpack("long padding")
                break
            sym, bits = self.lookup(buf)
            if bits > n:
                raise Hpack("bad padding")
            buf, n = emit(sym, bits)
        return bytes(out)

    def bits(self, syms):
        return "".join(format(self.codes[s][0], "0%db" % self.codes[s][1])
                       for s in syms)

    def reference(self, data):
        """RFC 7541 5.2 read bit by bit; None is a decoding error."""
        out, code, n = bytearray(), 0, 0
        for b in data:
            for k in range(7, -1, -1):
                code, n = code << 1 | (b >> k & 1), n + 1
                sym = self.by_code.get((n, code))
                if sym == 256:
                    return None
                if sym is not None:
                    out.append(sym)
                    code = n = 0
        return bytes(out) if n < 8 and code == (1 << n) - 1 else None


def pack(bits, pad="1"):
    bits += pad * (-len(bits) % 8)
    return int("1" + bits, 2).to_bytes(len(bits) // 8 + 1, "big")[1:]


VECTORS = {                                          # RFC 7541 C.4 and C.6
    b"www.example.com": "f1e3c2e5f23a6ba0ab90f4ff", b"no-cache": "a8eb10649cbf",
    b"custom-key": "25a849e95ba97d7f", b"custom-value": "25a849e95bb8e8b4bf",
    b"302": "6402", b"private": "aec3771a4b",
    b"Mon, 21 Oct 2013 20:13:21 GMT":
        "d07abe941054d444a8200595040b8166e082a62d1bff",
    b"https://www.example.com": "9d29ad171863c78f0b97c8e9ae82ae43d3"}


def check_huffman(huff):
    need(sum(2 ** (30 - n) for _, n in huff.codes.values()) == 2 ** 30,
         "Huffman: Kraft sum is not 1")
    code, last = 0, 0                                # the RFC code is canonical
    for n, sym in sorted((n, s) for s, (_, n) in huff.codes.items()):
        code <<= n - last
        need(huff.codes[sym] == (code, n), "Huffman: code of %d" % sym)
        code, last = code + 1, n
    for raw, enc in VECTORS.items():
        need(pack(huff.bits(raw)) == bytes.fromhex(enc)
             and huff.decode(bytes.fromhex(enc)) == raw, "RFC vector %r" % raw)
    seen = {"ok": 0, "rejected": 0}

    def compare(data):
        try:
            got = huff.decode(data)
        except Hpack:
            got = None
        need(got == huff.reference(data), "Huffman differs: %s" % data.hex())
        seen["ok" if got is not None else "rejected"] += 1
        return got
    for k in range(3):
        for t in itertools.product(range(256), repeat=k):
            compare(bytes(t))
    for a in (0x00, 0x07, 0x1F, 0x7F, 0xF8, 0xFE, 0xFF):
        for b in range(256):
            for d in (0x00, 0x01, 0x7F, 0x80, 0xF8, 0xFC, 0xFE, 0xFF):
                compare(bytes((a, b, d)))
                compare(bytes((0xFF, 0xFF, a, b, d)))
    for lead in range(14):                           # cross the 64-bit refill
        head = huff.bits([48] * lead)
        for s in range(256):
            body = head + huff.bits([s])
            raw = bytes([48] * lead + [s])
            good = pack(body)
            need(compare(good) == raw, "Huffman: valid padding rejected")
            need(compare(good + b"\xff") is None, "Huffman: long padding")
            need(compare(pack(body + "1" * 30 + huff.bits([97]))) is None,
                 "Huffman: EOS accepted")
            compare(good + b"\xff\xff\xff\xff")
            compare(pack(body, "0"))
    four = pack(huff.bits(b"aaaa"))
    need(huff.decode(four, 4) == b"aaaa", "Huffman: exact limit")
    try:
        huff.decode(four, 3)
        need(False, "Huffman: limit ignored")
    except Hpack:
        pass
    print("[PASS] Huffman: 257 canonical codes, %d RFC vectors, %d strings "
          "accepted / %d rejected as the RFC requires (EOS, padding > 7, "
          "zero padding)" % (len(VECTORS), seen["ok"], seen["rejected"]))


class Table:
    """Port of HeaderTable with real string sizes."""

    def __init__(self, static):
        self.static, self.ring, self.cap = static, [None] * 16, 16
        self.ins = self.ev = self.size = 0
        self.max = 4096

    def reduce(self, lim):
        while self.size > lim and self.ev < self.ins:
            s = self.ev % self.cap
            self.size -= field_size(self.ring[s])
            self.ring[s] = None
            self.ev += 1

    def resize(self, v):
        if v < self.max:
            self.reduce(v)
        self.max = v

    def insert(self, f):
        n = field_size(f)
        if n > self.max:
            self.reduce(0)
            return
        self.reduce(self.max - n)
        if self.ins - self.ev == self.cap:
            new = [None] * (2 * self.cap)
            for o in range(self.ev, self.ins):
                new[o % (2 * self.cap)] = self.ring[o % self.cap]
            self.ring, self.cap = new, 2 * self.cap
        self.ring[self.ins % self.cap] = f
        self.ins += 1
        self.size += n
        need(self.size <= self.max, "HeaderTable exceeds maxSize")

    def get(self, i):
        if 0 < i < len(self.static):
            return self.static[i]
        d = i - len(self.static)
        if 0 <= d < self.ins - self.ev:
            return self.ring[(self.ins - 1 - d) % self.cap]
        raise Hpack("Invalid index %d" % i)

    def live(self):
        return [self.ring[o % self.cap] for o in range(self.ev, self.ins)]

    def index_of(self, f):
        name = 0
        for i, g in enumerate(self.static[1:], 1):
            if g == f:
                return i, True
            if g[0] == f[0] and not name:
                name = i
        for d, g in enumerate(reversed(self.live())):
            if g == f:
                return len(self.static) + d, True
        for d, g in enumerate(reversed(self.live())):
            if g[0] == f[0] and not name:
                name = len(self.static) + d
        return name, False


def field_size(f):
    return len(f[0]) + len(f[1]) + OVERHEAD


class Codec:
    """Ports of Encoder.encodeTo and Decoder.decode."""

    def __init__(self, static, huff, max_list=-1):
        self.t, self.huff = Table(static), huff
        self.max_list, self.limit = max_list, 4096

    def string(self, raw):
        enc = pack(self.huff.bits(raw))
        if len(raw) >= len(enc):
            return write_int(len(enc), 0x80, 7) + enc
        return write_int(len(raw), 0, 7) + raw

    def encode(self, fields):
        out, total = b"", 0
        for f in fields:
            if self.max_list != -1:
                total += field_size(f)
                if total > self.max_list:
                    raise Hpack("Total header list size")
            i, entry = self.t.index_of(f)
            if entry:
                out += write_int(i, 0x80, 7)
                continue
            fits = field_size(f) <= self.t.max
            out += write_int(i, 0x40 if fits else 0, 6 if fits else 4)
            out += (b"" if i else self.string(f[0])) + self.string(f[1])
            if fits:
                self.t.insert(f)
        return out

    def decode(self, block):
        out, pos, first = [], 0, True

        def read_int(n):
            nonlocal pos
            v, used = decode_int(block[pos:], n)
            pos += used
            return v

        def read_string():
            nonlocal pos
            if pos >= len(block):
                raise Hpack("end")
            huffman = block[pos] & 0x80
            n = read_int(7)
            if n > len(block) - pos:
                raise Hpack("length")
            raw = block[pos:pos + n]
            pos += n
            raw = self.huff.decode(raw) if huffman else raw
            if not valid_utf8(raw):                  # String.fromUtf8
                raise Hpack("Failed to decode header string")
            return raw
        while pos < len(block):
            b = block[pos]
            if b & 0x80:
                f = self.t.get(read_int(7))
            elif b & 0xE0 == 0x20:
                if not first:
                    raise Hpack("size update not first")
                v = read_int(5)
                if v > self.limit:
                    raise Hpack("size update exceeds limit")
                self.t.resize(v)
                continue
            else:
                i = read_int(6 if b & 0x40 else 4)
                name = self.t.get(i)[0] if i else read_string()
                f = (name, read_string())
                if b & 0x40:
                    self.t.insert(f)
            first = False
            out.append(f)
        return out


STATIC = """:authority|:method GET|:method POST|:path /|:path /index.html
:scheme http|:scheme https|:status 200|:status 204|:status 206|:status 304
:status 400|:status 404|:status 500|accept-charset|accept-encoding gzip, deflate
accept-language|accept-ranges|accept|access-control-allow-origin|age|allow
authorization|cache-control|content-disposition|content-encoding
content-language|content-length|content-location|content-range|content-type
cookie|date|etag|expect|expires|from|host|if-match|if-modified-since
if-none-match|if-range|if-unmodified-since|last-modified|link|location
max-forwards|proxy-authenticate|proxy-authorization|range|referer|refresh
retry-after|server|set-cookie|strict-transport-security|transfer-encoding
user-agent|vary|via|www-authenticate"""


def load_static(text):
    block = re.search(r"STATIC_TABLE = \[(.*?)\n    \]", text, re.S).group(1)
    got = [(a.encode(), b.encode()) for a, b in
           re.findall(r'\("([^"]*)", "([^"]*)"\)', block)]
    want = [(b"", b"")] + [
        tuple(p.encode() for p in (row + " ").split(" ", 1))
        for row in STATIC.replace("\n", "|").split("|")]
    want = [(a, b.strip()) for a, b in want]
    need(got == want and len(got) == 62, "static table differs from RFC 7541 A")
    return got


def check_codec(static, huff):
    fields = [(b":method", b"GET"), (b"a", b"1"), (b"a", b"2"),
              (b"b", b"x" * 40), (b"etag", b"q")]
    blocks = [b for k in (1, 2) for b in itertools.product(fields, repeat=k)]
    sessions = 0
    for size in (0, 33, 34, 70, 110, 4096):
        for session in itertools.product(blocks, repeat=2):
            enc, dec = Codec(static, huff), Codec(static, huff)
            enc.t.resize(size)
            update = write_int(size, 0x20, 5)
            for block in session:
                wire = update + enc.encode(block)
                need(dec.decode(wire) == list(block), "HPACK round trip")
                need(enc.t.live() == dec.t.live(), "HPACK tables diverge")
                update = b""
            sessions += 1
    t = Table(static)                                # 16 -> 128 slots, wrapped
    for i in range(1000):
        t.insert((b"n", b"%d" % i))
        need(t.get(62) == (b"n", b"%d" % i)
             and t.get(61 + t.ins - t.ev) == t.live()[0], "ring lookup")
    need(t.cap == 128, "ring growth")
    print("[PASS] static table matches RFC 7541 A; Encoder/Decoder tables stay "
          "equal in %d two-block sessions; ring growth 16 -> 128" % sessions)


# ===================== ports of the WebSocket functions =====================
def check_utf8():
    states, todo = {(FRESH, ())}, [(FRESH, ())]
    checked = 0
    while todo:                                      # validator automaton
        v, path = todo.pop()
        for b in range(256):
            w, p = feed(v, b), path + (b,)
            checked += 1
            need(w[0] == valid_prefix_full(p), "UTF-8 state: %r" % (p,))
            if w[0] and not any(w == s for s, _ in states):
                states.add((w, p))
                todo.append((w, p))
    data = [t for k in range(3) for t in itertools.product(range(256),
                                                           repeat=k)]
    edge = (0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0)
    data += [(a, b, d) for a in range(0xE0, 0xF0) for b in range(256)
             for d in edge]
    data += [(a, b, d, e) for a in range(0xF0, 0x100) for b in range(256)
             for d in edge for e in (0x7F, 0x80, 0xBF, 0xC0)]
    for t in data:
        v = feed_all(FRESH, t)
        need((v[0] and v[1] == 0) == valid_utf8(t), "UTF-8: %r" % (t,))
    for t in [(0x41, 0xE0, 0xA0, 0x80), (0xF4, 0x8F, 0xBF, 0xBF),
              (0xED, 0xA0, 0x80), (0xF0, 0x80, 0x80, 0x80), (0xC2, 0x80, 0xC2)]:
        for cuts in itertools.product((0, 1), repeat=len(t) - 1):
            v, start = FRESH, 0
            for end in [i + 1 for i, c in enumerate(cuts) if c] + [len(t)]:
                v, start = feed_all(v, t[start:end]), end
            need((v[0] and v[1] == 0) == valid_utf8(t), "UTF-8 split")
    print("[PASS] Utf8Validator: %d automaton states x 256 bytes, %d strings, "
          "all fragment splits agree with RFC 3629" % (len(states), len(data)))


def valid_prefix_full(p):
    """True iff p can be extended to valid UTF-8."""
    return any(valid_utf8(p + t) for t in
               [()] + [(b,) + (0x80,) * k for b in (0x80, 0x90, 0xA0)
                       for k in range(3)])


def recv_status_ok(s):
    """Port of WebSocket.validateCloseFrame."""
    return not (s < 1000 or s >= 5000 or s in (1004, 1005, 1006, 1015)
                or 1016 <= s <= 2999)


def send_status_ok(s):
    """Port of the checks in writeCloseFrame and writeControlFrame."""
    return not (s >= 5000 or s < 1000 or s in (1005, 1006, 1015))


def frame_header(n):
    """Port of toWebSocketFrameBytesExceptPayload (server, unmasked)."""
    if n <= 125:
        return bytes([n])
    if n <= 65535:
        return bytes([126]) + n.to_bytes(2, "big")
    return bytes([127]) + n.to_bytes(8, "big")


def frame_length(h):
    """Port of WebSocket.updatePayloadLen; None is a protocol error."""
    if h[0] & 0x7F == 126:
        return int.from_bytes(h[1:3], "big")
    if h[0] & 0x7F == 127:
        return None if h[1] & 0x80 else int.from_bytes(h[1:9], "big")
    return h[0] & 0x7F


def check_ws_ports():
    ok = set(range(1000, 1004)) | set(range(1007, 1015)) | set(range(3000, 5000))
    need({s for s in range(65536) if recv_status_ok(s)} == ok,
         "received close status set")
    for n in list(range(65536 + 300)) + [2 ** 31, 2 ** 63 - 1]:
        need(frame_length(frame_header(n)) == n, "frame length round trip")
    need(frame_length(b"\x7f\x80" + b"\0" * 7) is None, "64-bit length MSB")
    print("[PASS] received close status: all 65536 values; frame length: "
          "header round trip for 0..65835 and 64-bit limits")


# ================================== FINDs ==================================
def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def raises(fn, *args):
    try:
        fn(*args)
        return None
    except Hpack as e:
        return str(e)


def report_finds(stdx, traces, static, huff):
    src = {}

    def has(name, pattern):
        if name not in src:
            src[name] = strip_comments(
                (stdx / HTTP / name).read_text(encoding="utf-8"))
        return re.search(pattern, src[name]) is not None

    def find(fid, present, where, what, how):
        if present:
            print("[FIND] %s %s\n       %s\n       trace: %s" % (
                fid, where, what, how))
        else:
            print("[NOTE] %s: %s no longer matches the audited code; "
                  "re-audit" % (fid, where))

    # HPACK-1: a client that has not seen SETTINGS yet, server limit 0
    peer, dec = Codec(static, huff), Codec(static, huff)
    dec.limit = 0
    dec.t.resize(0)
    b1, b2 = peer.encode([(b"a", b"1")]), peer.encode([(b"a", b"1")])
    need(dec.decode(b1) == [(b"a", b"1")], "HPACK-1 block 1")
    err = raises(dec.decode, b2)
    need(err == "Invalid index 62", "HPACK-1 not reproduced")
    find("HPACK-1", has("hpack_decoder.cj",
                        r"headerTableSizeLimit = limit\s+"
                        r"headerTable\.headerTableSize = limit")
         and has("http_server2_0.cj", r"decoder\.setHeaderTableSizeLimit\("),
         "http_server2_0.cj storeLocalSettings -> hpack_decoder.cj "
         "setHeaderTableSizeLimit",
         "a server headerTableSize < 4096 is enforced before the client ACKs "
         "SETTINGS (RFC 7541 4.2, RFC 9113 6.5.3): a conformant client gets "
         "COMPRESSION_ERROR",
         "limit=0, before ACK: HEADERS %s, HEADERS %s -> %s; model: %s" % (
             b1.hex(), b2.hex(), err, traces["HPACK-1"]))
    find("HPACK-2", not has("hpack_decoder.cj", r"(?i)\w*(acked|pending)\w*"),
         "hpack_decoder.cj Decoder.decode",
         "after an ACKed reduction a block without a leading size update is "
         "accepted (RFC 9113 4.3.1: MUST be COMPRESSION_ERROR); low impact",
         traces["HPACK-2"])

    # HPACK-3: the peer's table already holds one entry
    enc = Codec(static, huff)
    peer = Codec(static, huff)
    good, big = [(b"x", b"1")], [(b"y", b"2"), (b"z", b"3" * 60)]
    peer.decode(enc.encode(good))
    enc.max_list = 100
    need(raises(enc.encode, big), "HPACK-3 must throw")
    wire = enc.encode([(b"y", b"2")])
    got = peer.decode(wire)
    need(got == good, "HPACK-3 not reproduced")
    find("HPACK-3", has("hpack_encoder.cj",
                        r"bufPos = 0\s+throw HpackException"),
         "hpack_encoder.cj Encoder.encodeTo (SETTINGS_MAX_HEADER_LIST_SIZE "
         "check)",
         "the throw drops the encoded bytes but keeps the table insertions, so "
         "later blocks use indexes the peer resolves to other fields; "
         "HttpServer2 keeps writing queued frames for up to 1 s after the error",
         "send [x:1]; peer limit 100: encode [y:2, z:3*60] throws; encode "
         "[y:2] -> %s, which the peer decodes as x:1" % wire.hex())

    block = bytes([0x00, 0x01, 0x61, 0x01, 0xFF])
    err = raises(Codec(static, huff).decode, block)
    need(err, "HPACK-4 not reproduced")
    find("HPACK-4", has("hpack_decoder.cj", r"String\.fromUtf8\(block\["),
         "hpack_decoder.cj Decoder.decodeStringAt",
         "string literals are opaque octets (RFC 7541 5.2) and field values may "
         "hold 0x80-0xFF, but a non-UTF-8 value raises HpackException, which "
         "closes the whole connection with COMPRESSION_ERROR",
         "block %s (a: ff) -> %s" % (block.hex(), err))

    need(frame_length(b"\x7e\x00\x00") == 0, "WS-1 not reproduced")
    find("WS-1", has("websocket.cj",
                     r"payloadLength = toInt64\(extendedPayloadLength\)"
                     r"\s+case 127"),
         "websocket.cj WebSocket.updatePayloadLen",
         "a payload length not in the minimal number of bytes is accepted "
         "(RFC 6455 5.2 MUST)",
         "server reads 89 fe 0000 <4-byte key>: empty PING delivered; "
         "model: " + traces["WS-1"])
    find("WS-2", has("websocket.cj",
                     r"validateCloseFrame\(frame\)\s+\}\s+return frame"),
         "websocket.cj WebSocket.read",
         "no state records the peer's Close, so data frames after it are "
         "delivered (RFC 6455 1.4 and 5.5.1)", traces["WS-2"])
    diff = [s for s in range(65536) if send_status_ok(s) != recv_status_ok(s)]
    need(diff == [1004] + list(range(1016, 3000)), "WS-3 not reproduced")
    find("WS-3", has("websocket.cj",
                     r"status >= 5000 \|\| status < 1000 \|\| status == 1005 "
                     r"\|\| status == 1006 \|\| status == 1015\)"),
         "websocket.cj writeControlFrame / writeCloseFrame",
         "reserved close codes 1004 and 1016-2999 can be sent although read() "
         "rejects them (RFC 6455 7.4); write(CloseWebFrame, bytes) also skips "
         "the UTF-8 check of the reason (5.5.1)",
         "writeCloseFrame(status: 1004) -> 88 02 03ec; write(CloseWebFrame, "
         "03e8ff) -> 88 03 03e8ff")
    find("WS-4", has("websocket.cj",
                     r"isDataWebFrame\(frameType\) && isSentCloseFrame"),
         "websocket.cj writeFrame / failTheWebSocketConnection",
         "a second Close is sent when read() fails after the application sent "
         "one; robustness only, RFC 6455 has no explicit MUST NOT",
         "AppWriteClose(ok) -> read BAD() -> second Close(1002)")
    print("[NOTE] concurrent write() calls can interleave fragments "
          "(writeMutex is taken per frame); documented as unsupported")


def check_anchors(stdx):
    data = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    need(data["suite"] == "tla/stdx_protocols", "anchors.json: suite")
    need({a["model"] for a in data["anchors"]} == {m["name"] for m in MODELS},
         "anchors.json: model names")
    total = 0
    for a in data["anchors"]:
        need(a["repo"] == "cangjie-stdx", "anchors.json: repo")
        if stdx is None:
            continue
        path = stdx / a["file"]
        need(path.is_file(), "anchor file missing: %s" % path)
        text = path.read_text(encoding="utf-8")
        for sym in a["symbols"]:
            need(re.search(r"\b%s\b" % re.escape(sym), text),
                 "anchor missing: %s in %s" % (sym, a["file"]))
            total += 1
    if stdx is not None:
        print("[PASS] %d source anchors found in %s" % (total, stdx))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"),
                    help="cangjie-stdx checkout")
    args = ap.parse_args()
    stdx = args.stdx if args.stdx.is_dir() else None
    try:
        check_anchors(stdx)
        traces = {}
        for model in MODELS:
            check_identifiers(model)
            traces.update(check_model(model))
        check_integers()
        check_utf8()
        check_ws_ports()
        if stdx is None:
            print("[SKIP] %s not found: anchors, Huffman table, static table "
                  "and FIND checks not run" % args.stdx)
        else:
            huff = Huffman((stdx / HTTP / "hpack_quick_huffman.cj").read_text(
                encoding="utf-8"))
            static = load_static((stdx / HTTP / "hpack_header_table.cj")
                                 .read_text(encoding="utf-8"))
            check_huffman(huff)
            check_codec(static, huff)
            report_finds(stdx, traces, static, huff)
    except Failure as e:
        print("[FAIL] %s" % e)
        return 1
    print("[PASS] stdx_protocols: %d models, %d negative controls" % (
        len(MODELS), sum(len(m["controls"]) for m in MODELS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
