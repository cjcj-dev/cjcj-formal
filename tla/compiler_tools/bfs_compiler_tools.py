#!/usr/bin/env python3
"""Exhaustive BFS for the macro-library and LSP-framing protocols.

Mirrors MacroLibLifecycle.tla and LspFramingRecovery.tla: state fields, action
labels, constants and invariant names are the TLA+ identifiers, the default
constants are read from the .cfg files, and check_specs() enforces the match.
Standard library only.

  FIXED    the intended protocol; every invariant holds, every witness is hit.
  CONTROL  one guard removed; the named invariant must be violated.
  FIND     constants set to what the production source does; the violation is a
           defect of that source.  Reported, never fatal.

A FIXED pass therefore does NOT mean the production source is clean.

usage: bfs_compiler_tools.py [--cjcj DIR] [--tools DIR]
exit:  0 all checks pass, 1 otherwise
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections import deque, namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
PINS = os.path.join(HERE, "..", "..", "pins.json")
MAX_STATES = 2000000

# Distinct states reported by TLC for the .cfg constants.
TLC_DISTINCT = {"MacroLibLifecycle": 26812, "LspFramingRecovery": 9065}


def put(t, i, v):
    return t[:i] + (v,) + t[i + 1:]


class Result:
    def __init__(self):
        self.states = 0
        self.labels = set()
        self.violated = {}   # invariant -> shortest trace [(label, state)]
        self.witnesses = set()


def explore(model, const, **kw):
    """Full BFS.  Violations do not stop it, so each trace is a shortest one."""
    res = Result()
    parent = {}
    queue = deque()
    for s in model.init(const, **kw):
        if s not in parent:
            parent[s] = None
            queue.append(s)
    while queue:
        s = queue.popleft()
        res.states += 1
        for name, inv in model.INVARIANTS.items():
            if name not in res.violated and not inv(const, s):
                trace, cur = [], s
                while cur is not None:
                    prev = parent[cur]
                    trace.append((prev[0] if prev else "Init", cur))
                    cur = prev[1] if prev else None
                res.violated[name] = trace[::-1]
        for name, wit in model.WITNESSES.items():
            if name not in res.witnesses and wit(const, s):
                res.witnesses.add(name)
        for label, n in model.steps(const, s):
            res.labels.add(label.split("(")[0])
            if n not in parent:
                if len(parent) >= MAX_STATES:
                    raise SystemExit("state limit exceeded")
                parent[n] = (label, s)
                queue.append(n)
    return res


# --------------------------------------------------------------------------
class MacroLibLifecycle:
    """Handle ids are 1-based worker ids, as in the spec; 0 means none."""

    State = namedtuple("State", "focus lib wpc hold native registry bad loads closes "
                       "closing closed closeFailed fini cpc snap upc ident table live nextId")
    ACTIONS = ("LookupHit", "LookupMiss", "LoadImage", "SetOpened", "OpenAtomic", "LoadFails",
               "RegisterFails", "SubmitTask", "CompleteTask", "TaskWaitFails", "BeginClose",
               "CloseThrows", "FinishRuntime", "ContextCreated", "HandleOf", "ContextDisposed")

    @classmethod
    def init(cls, c):
        nw, nl, nc, nu = c["NumWorkers"], c["NumLibs"], c["NumClosers"], c["NumUnits"]
        none = frozenset()
        libs = [()]
        for _ in range(nw):
            libs = [x + (l,) for x in libs for l in range(nl)]
        for focus in ("macro", "ll"):
            for lib in libs:
                yield cls.State(focus, lib, ("idle",) * nw, (0,) * nw, none, none, none, (0,) * nl,
                                (0,) * nw, False, False, False, 0, ("start",) * nc, (none,) * nc,
                                ("none",) * nu, (0,) * nu, none, 0, 1)

    @classmethod
    def steps(cls, c, s):
        return cls.macro_steps(c, s) if s.focus == "macro" else cls.ll_steps(c, s)

    @staticmethod
    def macro_steps(c, s):
        out = []
        atomic, serial = c["AtomicOpen"], c["SerialResolve"]
        workers = range(len(s.wpc))
        for w in workers:
            pc, h, tag = s.wpc[w], w + 1, "(w%d)" % (w + 1)

            def go(label, new, **kw):
                out.append((label + tag, s._replace(wpc=put(s.wpc, w, new), **kw)))

            may = not serial or all(s.wpc[v] not in ("miss", "loaded") for v in workers if v != w)
            known = [x for x in s.registry if s.lib[x - 1] == s.lib[w]]
            first = atomic and pc == "idle" and may and not known
            loads = put(s.loads, s.lib[w], s.loads[s.lib[w]] + 1)
            if pc == "idle" and may and known:
                x = min(known)
                if x in s.bad:
                    go("LookupHit", "error")
                else:
                    go("LookupHit", "resolved", hold=put(s.hold, w, x))
            if pc == "idle" and may and not known and not atomic:
                go("LookupMiss", "miss")
            if pc == "miss":
                go("LoadImage", "loaded", native=s.native | {h}, loads=loads, hold=put(s.hold, w, h))
            if pc == "loaded":
                go("SetOpened", "resolved", registry=s.registry | {h})
            if first:
                go("OpenAtomic", "resolved", native=s.native | {h}, registry=s.registry | {h},
                   loads=loads, hold=put(s.hold, w, h))
            if pc == "miss" or first:
                go("LoadFails", "error")
                go("RegisterFails", "error", native=s.native | {h}, loads=loads, bad=s.bad | {h},
                   registry=s.registry | {h} if c["TrackOnRegisterFailure"] else s.registry)
            if pc == "resolved" and (not serial or
                                     all(p not in ("idle", "miss", "loaded") for p in s.wpc)):
                go("SubmitTask", "rejected" if s.closing else "running")
            if pc == "running":
                go("CompleteTask", "done")
                go("TaskWaitFails", "stuck")
        running, stuck = "running" in s.wpc, "stuck" in s.wpc
        for i, pc in enumerate(s.cpc):
            tag = "(c%d)" % (i + 1)
            if pc == "start" and (not (c["SerializeClosers"] and s.closing)
                                  or s.closed or s.closeFailed):
                new = "threw" if s.closeFailed else "returned" if s.closed else "draining"
                snap = (frozenset() if c["KeepMapped"] or s.closed or s.closeFailed else s.registry)
                out.append(("BeginClose" + tag, s._replace(
                    closing=True, cpc=put(s.cpc, i, new), snap=put(s.snap, i, snap))))
            if pc == "draining" and c["WaitOutstanding"] and stuck:
                out.append(("CloseThrows" + tag, s._replace(
                    closeFailed=True, cpc=put(s.cpc, i, "threw"))))
            if pc == "draining" and (not c["WaitOutstanding"] or not (running or stuck)):
                snap = s.snap[i]
                out.append(("FinishRuntime" + tag, s._replace(
                    fini=s.fini + 1, closed=True, cpc=put(s.cpc, i, "returned"),
                    native=s.native - snap, registry=s.registry - snap,
                    closes=tuple(n + (w + 1 in snap) for w, n in enumerate(s.closes)))))
        return out

    @staticmethod
    def ll_steps(c, s):
        out = []
        for u, pc in enumerate(s.upc):
            tag = "(u%d)" % (u + 1)
            if pc == "none":
                out.append(("ContextCreated" + tag, s._replace(
                    upc=put(s.upc, u, "live"), live=s.live + 1)))
            if pc == "live":
                out.append(("HandleOf" + tag, s._replace(
                    upc=put(s.upc, u, "handled"), ident=put(s.ident, u, s.nextId),
                    table=s.table | {(s.nextId, u)}, nextId=s.nextId + 1)))
            if pc == "handled" or (pc == "disposed" and not c["DisposeOnce"]):
                last = s.live - 1 == 0
                out.append(("ContextDisposed" + tag, s._replace(
                    upc=put(s.upc, u, "disposed" if pc == "handled" else "redisposed"),
                    live=s.live - 1, table=frozenset() if last else s.table,
                    nextId=1 if last and not c["NeverReuseIds"] else s.nextId)))
        return out

    INVARIANTS = {
        "TypeOK": lambda c, s: (
            s.focus in ("macro", "ll") and 0 <= s.fini <= len(s.cpc)
            and set(s.wpc) <= {"idle", "miss", "loaded", "resolved", "running", "stuck", "done",
                               "rejected", "error"}
            and set(s.cpc) <= {"start", "draining", "returned", "threw"}
            and set(s.upc) <= {"none", "live", "handled", "disposed", "redisposed"}),
        "NoCloseWhileHeld": lambda c, s: all(
            h in s.native for p, h in zip(s.wpc, s.hold)
            if p in ("loaded", "resolved", "running", "stuck")),
        "SingleLoadPerLibrary": lambda c, s: max(s.loads) <= 1,
        "RegistryMatchesMapped": lambda c, s: s.registry <= s.native and all(
            h in s.registry or s.wpc[h - 1] == "loaded" for h in s.native),
        "NoDoubleClose": lambda c, s: max(s.closes) <= 1,
        "FiniOnlyWhenQuiescent": lambda c, s: s.fini == 0 or not (
            "running" in s.wpc or "stuck" in s.wpc),
        "AtMostOneFini": lambda c, s: s.fini <= 1,
        "LiveHandleResolves": lambda c, s: all(
            (s.ident[u], u) in s.table for u, p in enumerate(s.upc) if p == "handled"),
        "StaleHandleNeverAliases": lambda c, s: not any(
            i == s.ident[u] and v != u for u, p in enumerate(s.upc)
            if p in ("disposed", "redisposed") for i, v in s.table),
        "TableReleasedWhenIdle": lambda c, s: not s.table or any(
            p not in ("none", "disposed") for p in s.upc),
    }
    WITNESSES = {
        "two calls share one image": lambda c, s: any(
            s.hold[a] and s.hold[a] == s.hold[b] and s.wpc[a] == s.wpc[b] == "running"
            for a in range(len(s.wpc)) for b in range(a)),
        "failed registration recorded": lambda c, s: bool(s.bad & s.registry),
        "submit rejected after close began": lambda c, s: "rejected" in s.wpc,
        "both closers return after one fini": lambda c, s: (
            s.fini == 1 and set(s.cpc) == {"returned"} and "done" in s.wpc),
        "both closers see the task failure": lambda c, s: set(s.cpc) == {"threw"},
        "handle table released then reused": lambda c, s: (
            "disposed" in s.upc and "handled" in s.upc and len(s.table) == 1),
    }


# --------------------------------------------------------------------------
class LspFramingRecovery:
    State = namedtuple("State", "kinds stream fed pending contentLength discard resync mode "
                       "delivered replies")
    ACTIONS = ("FeedChunk", "ResyncFound", "ResyncMore", "HeaderIncomplete", "HeaderTooLarge",
               "RejectHeader", "RejectOversize", "AcceptHeader", "BodyIncomplete", "Deliver")
    KINDS = ("req", "cancel", "over", "bad", "junk")

    @staticmethod
    def body_len(c, k):
        return 2 if k == "req" else c["MaxContent"] + 1 if k == "over" else 1

    @classmethod
    def body_of(cls, c, f, k):
        return tuple(("body", f, n) for n in range(1, cls.body_len(c, k) + 1))

    @classmethod
    def frame_of(cls, c, f, k):
        junk = tuple(("junk", f, n) for n in range(1, c["MaxHeader"] + 2)) if k == "junk" else ()
        return junk + (("hdr", f, 0), ("sep", f, 0)) + cls.body_of(c, f, k)

    @classmethod
    def init(cls, c, kinds=KINDS):
        combos = [()]
        for _ in range(c["NumFrames"]):
            combos = [x + (k,) for x in combos for k in kinds]
        for ks in combos:
            stream = sum((cls.frame_of(c, i + 1, k) for i, k in enumerate(ks)), ())
            yield cls.State(ks, stream, 0, (), 0, 0, False, "feed", (), (0,) * len(ks))

    @classmethod
    def steps(cls, c, s):
        if s.mode == "drain":
            return [cls.drain(c, s)]
        out = []
        for n in range(1, min(c["MaxChunk"], len(s.stream) - s.fed) + 1):
            chunk = s.stream[s.fed:s.fed + n]
            if s.discard >= n:
                new = s._replace(discard=s.discard - n)
            else:
                new = s._replace(discard=0, pending=s.pending + chunk[s.discard:])
            out.append(("FeedChunk(%d)" % n, new._replace(fed=s.fed + n, mode="drain")))
        return out

    @classmethod
    def drain(cls, c, s):
        """One TryReadMessage step; the drain loop is deterministic."""
        p = s.pending

        def bad(tok):
            return s.kinds[tok[1] - 1] == "bad"

        if s.resync:
            hits = [i for i, t in enumerate(p) if t[0] == "hdr" and not bad(t)]
            if hits:
                return "ResyncFound", s._replace(pending=p[hits[0]:], resync=False)
            return "ResyncMore", s._replace(pending=(), mode="feed")
        if s.contentLength > 0:
            if len(p) < s.contentLength and (c["WaitForBody"] or not p):
                return "BodyIncomplete", s._replace(mode="feed")
            body = p[:s.contentLength]
            f = body[0][1]
            silent = s.kinds[f - 1] == "cancel" and not c["ReplyToCancel"]
            return "Deliver", s._replace(
                pending=p[s.contentLength:] if c["KeepRemainder"] else (), contentLength=0,
                delivered=s.delivered + (body,),
                replies=s.replies if silent else put(s.replies, f - 1, s.replies[f - 1] + 1))
        cut = next((i for i, t in enumerate(p) if t[0] == "sep"), -1)
        if cut < 0:
            if len(p) <= c["MaxHeader"]:
                return "HeaderIncomplete", s._replace(mode="feed")
            return "HeaderTooLarge", s._replace(pending=(), resync=c["ResyncScan"])
        rest = p[cut + 1:]
        hdr = next((t for i, t in enumerate(p[:cut])
                    if t[0] == "hdr" and (i == 0 or p[i - 1][0] != "body")), None)
        if hdr is None or bad(hdr):
            return "RejectHeader", s._replace(pending=rest, resync=c["ResyncScan"])
        length = cls.body_len(c, s.kinds[hdr[1] - 1])
        if c["BoundLength"] and length > c["MaxContent"]:
            if not c["DiscardOversize"]:
                return "RejectOversize", s._replace(pending=rest)
            return "RejectOversize", s._replace(
                pending=rest[length:], discard=max(0, length - len(rest)))
        return "AcceptHeader", s._replace(pending=rest, contentLength=length)

    @staticmethod
    def ids(s):
        return [b[0][1] for b in s.delivered]

    INVARIANTS = {
        "TypeOK": lambda c, s: (0 <= s.fed <= len(s.stream) and s.mode in ("feed", "drain")
                                and s.discard >= 0 and s.contentLength >= 0),
        "BoundedBuffer": lambda c, s: (
            s.contentLength <= c["MaxContent"]
            and len(s.pending) <= max(c["MaxHeader"], c["MaxContent"]) + c["MaxChunk"]),
        "DiscardImpliesEmpty": lambda c, s: s.discard == 0 or not s.pending,
        "DeliveredIntact": lambda c, s: all(
            b == LspFramingRecovery.body_of(c, b[0][1], s.kinds[b[0][1] - 1]) for b in s.delivered),
        "FifoOrder": lambda c, s: all(
            a < b for a, b in zip(LspFramingRecovery.ids(s), LspFramingRecovery.ids(s)[1:])),
        "NoValidFrameLost": lambda c, s: (
            s.mode != "feed" or s.fed != len(s.stream)
            or {i + 1 for i, k in enumerate(s.kinds) if k in ("req", "cancel")}
            <= set(LspFramingRecovery.ids(s))),
        "OneReplyPerRequest": lambda c, s: all(
            n == (1 if i + 1 in LspFramingRecovery.ids(s) and s.kinds[i] != "cancel" else 0)
            for i, n in enumerate(s.replies)),
    }
    WITNESSES = {
        "request delivered after malformed header": lambda c, s: (
            s.kinds[:2] == ("bad", "req") and 2 in LspFramingRecovery.ids(s)),
        "request delivered after oversized frame": lambda c, s: (
            s.kinds[:2] == ("over", "req") and 2 in LspFramingRecovery.ids(s)),
        "request delivered after too-large header": lambda c, s: (
            s.kinds[:2] == ("junk", "req") and LspFramingRecovery.ids(s)[:1] == [2]),
        "oversized body discarded across reads": lambda c, s: s.discard > 0,
        "coalesced frames kept after delivery": lambda c, s: (
            len(s.delivered) == 1 and s.mode == "drain" and any(t[0] == "hdr" for t in s.pending)),
        "cancel delivered without reply": lambda c, s: any(
            s.kinds[f - 1] == "cancel" and s.replies[f - 1] == 0
            for f in LspFramingRecovery.ids(s)),
    }


MODELS = {"MacroLibLifecycle": MacroLibLifecycle, "LspFramingRecovery": LspFramingRecovery}

CONTROLS = (
    ("MacroLibLifecycle", {"AtomicOpen": False}, "SingleLoadPerLibrary"),
    ("MacroLibLifecycle", {"TrackOnRegisterFailure": False}, "RegistryMatchesMapped"),
    ("MacroLibLifecycle", {"KeepMapped": False}, "NoCloseWhileHeld"),
    ("MacroLibLifecycle", {"KeepMapped": False, "SerializeClosers": False}, "NoDoubleClose"),
    ("MacroLibLifecycle", {"WaitOutstanding": False}, "FiniOnlyWhenQuiescent"),
    ("MacroLibLifecycle", {"SerializeClosers": False}, "AtMostOneFini"),
    ("MacroLibLifecycle", {"DisposeOnce": False}, "LiveHandleResolves"),
    ("MacroLibLifecycle", {"NeverReuseIds": False}, "StaleHandleNeverAliases"),
    ("LspFramingRecovery", {"ResyncScan": False}, "NoValidFrameLost"),
    ("LspFramingRecovery", {"DiscardOversize": False}, "NoValidFrameLost"),
    ("LspFramingRecovery", {"BoundLength": False}, "BoundedBuffer"),
    ("LspFramingRecovery", {"KeepRemainder": False}, "NoValidFrameLost"),
    ("LspFramingRecovery", {"WaitForBody": False}, "DeliveredIntact"),
    ("LspFramingRecovery", {"ReplyToCancel": True}, "OneReplyPerRequest"),
)


# --------------------------------------------------------------------------
class ByteFramer:
    """Transliteration of MessageFramer (Framing.cj), with its real limits.

    resync=True adds the intended recovery: after a header block whose length
    is unknown, drop input up to the next complete Content-Length line.

    The real Framing.cj of cjcj-tools b5499de5, compiled and driven by the same
    loop, gave the same delivered and error counts for the "abc", missing and
    oversized cases below.
    """
    MAX_CONTENT_LENGTH = 33554432
    MAX_HEADER_BYTES = 65536
    LINE = re.compile(rb"Content-Length:[ \t]*[0-9]{1,18}[ \t]*\r?\n")
    TAIL = 64  # enough to keep a Content-Length line split between two reads

    def __init__(self, resync):
        self.fix, self.resync = resync, False
        self.pending, self.length, self.discard = b"", -1, 0

    def feed_chunk(self, data):
        if self.discard > 0:
            if len(data) <= self.discard:
                self.discard -= len(data)
                return
            data, self.discard = data[self.discard:], 0
        self.pending += data

    def reject(self, message):
        self.resync = self.fix
        raise ValueError(message)

    def try_read_message(self):
        if self.resync:
            hit = self.LINE.search(self.pending)
            if not hit:
                self.pending = self.pending[-self.TAIL:]
                return None
            self.pending, self.resync = self.pending[hit.start():], False
        if self.length < 0:
            ends = [(i, n) for i, n in ((self.pending.find(b"\n\n"), 2),
                                        (self.pending.find(b"\r\n\r\n"), 4)) if i >= 0]
            if not ends:
                if len(self.pending) > self.MAX_HEADER_BYTES:
                    self.pending = b""
                    self.reject("Header too large")
                return None
            cut, sep = min(ends)
            header, self.pending = self.pending[:cut], self.pending[cut + sep:]
            length = 0
            for line in header.split(b"\n"):
                line = line.strip()
                if line.startswith(b"Content-Length:"):
                    raw = line[15:].strip()
                    if not re.fullmatch(rb"[0-9]{1,18}", raw):
                        self.reject("Invalid Content-Length")
                    length = int(raw)
            if length <= 0:
                self.reject("Invalid Content-Length")
            if length > self.MAX_CONTENT_LENGTH:
                self.discard = max(0, length - len(self.pending))
                self.pending = self.pending[length:]
                raise ValueError("Invalid Content-Length")
            self.length = length
        if len(self.pending) < self.length:
            return None
        body, self.pending = self.pending[:self.length], self.pending[self.length:]
        self.length = -1
        return body


def serve(framer, data, chunk=4096):
    """The read loop of packages/lsp/server/src/main.cj."""
    got, errors, peak = [], 0, 0
    for i in range(0, len(data), chunk):
        framer.feed_chunk(data[i:i + chunk])
        peak = max(peak, len(framer.pending))
        while True:
            try:
                message = framer.try_read_message()
            except ValueError:
                errors += 1
                continue
            if message is None:
                break
            got.append(message)
    return got, errors, peak


def frame(body, header=None):
    return (header or b"Content-Length: %d" % len(body)) + b"\r\n\r\n" + body


def byte_cases():
    valid = [b'{"jsonrpc":"2.0","id":%d,"method":"textDocument/hover"}' % i for i in range(1000)]
    tail = b"".join(frame(b) for b in valid)
    lost = b'{"jsonrpc":"2.0","id":-1,"method":"x"}'
    over = ByteFramer.MAX_CONTENT_LENGTH + 1
    return valid, (
        ("Content-Length: abc", frame(lost, b"Content-Length: abc") + tail),
        ("Content-Length: -5", frame(lost, b"Content-Length: -5") + tail),
        ("missing Content-Length", frame(lost, b"Content-Type: x") + tail),
        ("19-digit Content-Length", frame(lost, b"Content-Length: 9" + b"0" * 18) + tail),
        ("header over 65536 bytes", frame(lost, b"X: " + b"a" * 70000) + tail),
        ("33554433-byte body", frame(b"x" * over) + tail),
    )


# --------------------------------------------------------------------------
FAILED = []


def check(ok, text):
    print("[%s] %s" % ("PASS" if ok else "FAIL", text), flush=True)
    if not ok:
        FAILED.append(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def parse_cfg(name):
    text = read(os.path.join(HERE, name + ".cfg"))
    const = {}
    for key, val in re.findall(r"^\s+(\w+) = (\w+)$", text, re.M):
        const[key] = val == "TRUE" if val in ("TRUE", "FALSE") else int(val)
    return const, re.findall(r"^INVARIANT (\w+)$", text, re.M)


def names_after(keyword, text):
    block = re.search(r"^%s\b(.*?)\n[ \t]*\n" % keyword, text, re.M | re.S).group(1)
    return re.findall(r"\w+", re.sub(r"\\\*.*", "", block))


def check_specs(name, model, const, invariants):
    text = read(os.path.join(HERE, name + ".tla"))
    defs = set(re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", text, re.M))
    nexts = "".join(re.findall(r"^\w*Next ==.*?\n\n", text, re.M | re.S))
    used = {a for a in re.findall(r"\w+", nexts) if a in defs and not a.endswith("Next")}
    check(re.search(r"^-+ MODULE (\w+) -+$", text, re.M).group(1) == name, name + ": module name")
    check(set(names_after("CONSTANTS", text)) == set(const), name + ": constants match .cfg")
    check(names_after("VARIABLES", text) == list(model.State._fields),
          name + ": variables match the Python state")
    check(set(model.ACTIONS) == used - {"Workers", "Closers", "Units"}, name + ": actions match Next")
    check(set(invariants) == set(model.INVARIANTS) and set(invariants) <= defs,
          name + ": invariants match .cfg and .tla")


def git_show(repo, commit, path):
    try:
        p = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (commit, path)],
                           capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def check_symbols(where, text, symbols):
    gone = ["<file>"] if text is None else [
        x for x in symbols if not re.search(r"\b%s\b" % re.escape(x), text)]
    check(not gone, "anchors %s%s" % (where, " missing " + ", ".join(gone) if gone else ""))


def check_anchors(dirs):
    anchors = json.loads(read(os.path.join(HERE, "anchors.json")))["anchors"]
    check({a["model"] for a in anchors} == set(MODELS), "anchors.json covers both models")
    pin = json.loads(read(PINS))["repos"]["tools"]["sha"] if os.path.isfile(PINS) else None
    for a in anchors:
        root = dirs[a["repo"]]
        if not root:
            print("[SKIP] anchors %s: no %s directory given" % (a["file"], a["repo"]))
            continue
        path = os.path.join(root, a["file"])
        check_symbols("%s:%s" % (a["repo"], a["file"]),
                      read(path) if os.path.isfile(path) else None, a["symbols"])
        if a["repo"] == "cjcj-tools" and pin:
            text = git_show(root, pin, a["file"])
            if text is None:
                print("[SKIP] anchors %s: not readable at pin %s" % (a["file"], pin[:8]))
            else:
                check_symbols("%s@%s:%s" % (a["repo"], pin[:8], a["file"]), text, a["symbols"])


def show_trace(trace, render):
    for i, (label, s) in enumerate(trace):
        print("         %d. %-20s %s" % (i, label, render(s)))


def render_macro(s):
    return "calls=%s loads=%s mapped=%s registered=%s" % (
        "/".join(s.wpc), list(s.loads), sorted(s.native), sorted(s.registry))


def render_lsp(s):
    return "pending=[%s]%s delivered=%s" % (
        " ".join("%s%d" % t[:2] for t in s.pending),
        " contentLength=%d" % s.contentLength if s.contentLength else "", LspFramingRecovery.ids(s))


def source_state(root, path, needles):
    """Whether the production text behind a finding is still what was modeled."""
    if not root or not os.path.isfile(os.path.join(root, path)):
        return "source not checked"
    text = re.sub(r"\s+", " ", read(os.path.join(root, path)))
    return ("source still matches" if all(n in text for n in needles)
            else "SOURCE CHANGED, re-check this finding")


def find_probes(macro, lsp, dirs):
    """What the modeled production source does.  Never fatal."""
    where = "packages/lsp/protocol/src/Framing.cj"
    res = explore(LspFramingRecovery, dict(lsp, NumFrames=2, ResyncScan=False))
    trace = res.violated.get("NoValidFrameLost")
    if trace:
        print("[FIND] LSP-DESYNC: cjcj-tools %s MessageFramer.TryReadMessage (%s)" % (
            where, source_state(dirs["cjcj-tools"], where, (
                'if (!hasLength || length <= 0) { throw IllegalArgumentException("Invalid Content-Length") }',
                'pending.clear() throw IllegalArgumentException("Header too large")'))))
        print("       A header block without a usable length is consumed but its body is not, so the\n"
              "       body becomes the start of the next header, which then fails the same way.")
        print("       shortest trace, frames %s:" % (trace[0][1].kinds,))
        show_trace(trace, render_lsp)
        for name, data in byte_cases()[1]:
            got, errors, _ = serve(ByteFramer(False), data)
            print("       bytes: %-24s then 1000 valid requests: %4d delivered, %4d errors"
                  % (name, len(got), errors))

    where = "packages/macro/src/InvokeUtil.cj"
    res = explore(MacroLibLifecycle, dict(macro, TrackOnRegisterFailure=False, AtomicOpen=False,
                                          SerialResolve=True, NumWorkers=2, NumLibs=1))
    trace = res.violated.get("SingleLoadPerLibrary")
    if trace:
        print("[FIND] MACRO-UNTRACKED (low): cjcj %s OpenMacroInNamespace (%s)" % (
            where, source_state(dirs["cjcj"], where, (
                "Errorln(message) return Some(RuntimeHandle(path))",))))
        print("       When RegisterMacroHostDispatchInNamespace fails, the mapped image is dropped for a\n"
              "       closed handle: openedLibHandles never lists it and the next call maps it again.")
        show_trace(trace, render_macro)

    res = explore(MacroLibLifecycle, dict(macro, AtomicOpen=False, NumWorkers=2, NumLibs=1))
    trace = res.violated.get("SingleLoadPerLibrary")
    if trace:
        print("[FIND] MACRO-OPEN-RACE (latent): cjcj %s OpenMacroLibrary (%s)" % (
            where, source_state(dirs["cjcj"], where, (
                "found } if (let Some(opened) <- existing) { return opened }",))))
        print("       Lookup and SetOpenedLibHandles are separate critical sections.  Current callers\n"
              "       resolve on one thread first, so by inspection no production path reaches this.")
        show_trace(trace, render_macro)


def main():
    ap = argparse.ArgumentParser(description="BFS model checker for tla/compiler_tools")
    ap.add_argument("--cjcj", help="cjcj checkout, enables its anchor checks")
    ap.add_argument("--tools", help="cjcj-tools checkout, enables its anchor checks")
    args = ap.parse_args()
    dirs = {"cjcj": args.cjcj, "cjcj-tools": args.tools}
    t0 = time.time()
    consts, labels = {}, {name: set() for name in MODELS}

    for name, model in MODELS.items():
        const, invariants = parse_cfg(name)
        consts[name] = const
        check_specs(name, model, const, invariants)
        res = explore(model, const)
        labels[name] |= res.labels
        check(not res.violated, "FIXED %s: %d states, violated: %s" % (
            name, res.states, ", ".join(res.violated) or "none"))
        check(res.states == TLC_DISTINCT[name],
              "FIXED %s: state count equals TLC's %d" % (name, TLC_DISTINCT[name]))
        unseen = sorted(set(model.WITNESSES) - res.witnesses)
        check(not unseen, "FIXED %s: %d of %d witnesses reached%s" % (
            name, len(res.witnesses), len(model.WITNESSES),
            "; missing " + ", ".join(unseen) if unseen else ""))

    macro, lsp = consts["MacroLibLifecycle"], consts["LspFramingRecovery"]
    res = explore(MacroLibLifecycle, dict(macro, AtomicOpen=False, SerialResolve=True))
    labels["MacroLibLifecycle"] |= res.labels
    check(not res.violated, "SOURCE MacroLibLifecycle: separate lookup and publish is safe while "
          "resolution is serial, %d states" % res.states)
    res = explore(LspFramingRecovery, dict(lsp, ResyncScan=False), kinds=("req", "cancel", "over"))
    check(not res.violated, "SOURCE LspFramingRecovery: production recovers from numeric oversized "
          "frames, %d states" % res.states)

    for name, change, expected in CONTROLS:
        res = explore(MODELS[name], dict(consts[name], **change))
        labels[name] |= res.labels
        text = ", ".join("%s=%s" % (k, str(v).upper()) for k, v in change.items())
        check(expected in res.violated, "CONTROL %s %s: %s %s" % (
            name, text, expected, "violated in %d steps" % (len(res.violated[expected]) - 1)
            if expected in res.violated else "NOT violated"))
    for name, model in MODELS.items():
        check(labels[name] == set(model.ACTIONS), name + ": every action is exercised")

    # No constant breaks these two, so show that the predicates are not vacuous.
    s = next(LspFramingRecovery.init(lsp, kinds=("req",)))
    a, b = (LspFramingRecovery.body_of(lsp, f, "req") for f in (1, 2))
    check(not LspFramingRecovery.INVARIANTS["FifoOrder"](lsp, s._replace(delivered=(b, a))),
          "predicate FifoOrder rejects a reordered delivery")
    check(not LspFramingRecovery.INVARIANTS["DiscardImpliesEmpty"](
        lsp, s._replace(discard=1, pending=a)), "predicate DiscardImpliesEmpty rejects a mixed buffer")

    valid, cases = byte_cases()
    limit = ByteFramer.MAX_CONTENT_LENGTH + 4096
    for name, data in cases:
        got, _, peak = serve(ByteFramer(True), data)
        check(got == valid and peak <= limit, "BYTES intended framer after %s: %d of 1000 delivered, "
              "peak buffer %d bytes" % (name, len(got), peak))

    check_anchors(dirs)
    find_probes(macro, lsp, dirs)
    print("%s: %d failure(s), %.1fs" % ("FAIL" if FAILED else "PASS", len(FAILED), time.time() - t0))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
