#!/usr/bin/env python3
"""Exhaustive BFS mirror of Http1KeepAliveChunked.tla (standard library only).

Checks, in order:
  1. identifiers agree between the .tla, the .cfg and this file
  2. the fixed protocol satisfies every invariant, reaches every witness, never
     deadlocks, and has the same number of distinct states as TLC reports
  3. each protection is load-bearing: removing it breaks the named invariant
  4. the 1d65f0de profile breaks exactly the invariants AUDIT.md says it does
  5. the chunk-size and Content-Length/Transfer-Encoding parsers, by enumeration
  6. anchors.json and source guards against the stdx tree (--stdx DIR)

Findings that are still open in the source are printed as [FIND]. They do not
change the exit status: 0 means the checks passed, not that stdx is bug-free.
"""
import argparse
import itertools
import json
import os
import re
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = "Http1KeepAliveChunked"
DEFAULT_STDX = "/tmp/wt_stdx_enc_log"
HTTP = "src/stdx/net/http/"

BOUNDS = {"NumConns": 3, "NumReqs": 2, "PoolSize": 2, "MaxExchanges": 3}
# Protections missing at 1d65f0de, then protections it already has.
MISSING = ["CheckResidue", "CloseOnSkippedBody", "LatchBodyError", "HonorResponseClose"]
PRESENT = ["RejectAmbiguous", "HonorShouldClose", "DrainBody", "GuardTimer", "AtomicPop"]
FIXED = {k: True for k in MISSING + PRESENT}
# Distinct states reported by TLC 2.19 for the shipped .cfg. Re-run TLC and
# update this after any change to the model.
TLC_DISTINCT_STATES = 32517

VARIABLES = ["role", "ambAccepted", "pool", "open", "used", "wire", "owed", "must",
             "holder", "rst", "unsent", "budget", "sPhase", "sShape", "sWire", "sOwn",
             "sParse", "sErr", "sReqClose", "sAnnounced"]
ACTIONS = ["CheckoutPool", "CheckoutNew", "SendBody", "Respond", "ReadBody", "AbortBody",
           "StaleTimer", "SHead", "SHandlerRead", "SHandlerDone", "SDrain", "SRespond",
           "SNext"]

STEP = {("cl", "D"): "eof", ("size", "S1"): "data", ("size", "S0"): "trailer",
        ("data", "D"): "crlf", ("crlf", "CRLF"): "size", ("trailer", "END"): "eof"}
RESP = {"EMPTY": (None, ()), "CL1": ("cl", ("D",)),
        "CHUNK": ("size", ("S1", "D", "CRLF", "S0", "END")), "CHUNKBAD": ("size", ("BAD",)),
        "UNTIL": ("until", ("D",)), "AMB": ("cl", ("D",))}
REQ = {"NOBODY": ("eof", 0, ("REQ",)), "CL1": ("cl", 1, ("D", "REQ")),
       "CHUNK": ("size", 5, ("S1", "D", "CRLF", "S0", "END", "REQ")),
       "BADSIZE": ("size", 4, ("BAD", "S0", "END", "REQ")),
       "BADTRAILER": ("size", 3, ("S0", "TBAD", "REQ")), "AMB": ("cl", 1, ("D", "REQ"))}


def parse_tok(st, t):
    return STEP.get((st, t), "err")


def put(tup, i, v):
    return tup[:i] + (v,) + tup[i + 1:]


# Client state: (amb, pool, conns, reqs, budget)
#   conns[c] = (open, used, wire, owed, must); reqs[r] = (holder or -1, rst, unsent)
# Server state: (amb, phase, shape, wire, own, parse, err, reqClose, announced)
IDLE = (-1, "idle", False)


def init_states():
    conns = ((False, False, (), False, False),) * BOUNDS["NumConns"]
    yield ("client", (False, (), conns, (IDLE,) * BOUNDS["NumReqs"], BOUNDS["MaxExchanges"]))
    for shape, (_, own, wire) in REQ.items():
        for rc in (False, True):
            yield ("server", (False, "head0", shape, wire, own, "none", False, rc, False))


def client_next(s, f):
    amb, pool, conns, reqs, budget = s
    in_use = sum(q[0] >= 0 for q in reqs)

    def close(r, c, a=amb):
        return (a, pool, put(conns, c, (False, True, (), False, False)), put(reqs, r, IDLE), budget)

    def release(r, c, wire, owed, must, a=amb):
        if f["HonorShouldClose"] and must:
            return "close:must", close(r, c, a)
        if f["CheckResidue"] and wire:
            return "close:residue", close(r, c, a)
        if len(pool) >= BOUNDS["PoolSize"]:
            return "close:evict", close(r, c, a)
        node = (conns[c][0], True, wire, owed, must)
        return "pooled", (a, (c,) + pool, put(conns, c, node), put(reqs, r, IDLE), budget)

    for r, (c, rst, unsent) in enumerate(reqs):
        if rst == "idle":
            if budget > 0 and in_use < BOUNDS["PoolSize"]:
                fresh = [i for i, n in enumerate(conns) if not n[1]]
                for b in (False, True):
                    if pool:
                        rest = pool[1:] if f["AtomicPop"] else pool
                        yield ("CheckoutPool", f"r{r+1} takes c{pool[0]+1} body={b}", "reused",
                               (amb, rest, conns, put(reqs, r, (pool[0], "await", b)), budget - 1))
                    if fresh:
                        n = fresh[0]
                        yield ("CheckoutNew", f"r{r+1} opens c{n+1} body={b}", "",
                               (amb, pool, put(conns, n, (True, True, (), False, False)),
                                put(reqs, r, (n, "await", b)), budget - 1))
            continue
        opened, used, wire, owed, must = conns[c]
        yield "AbortBody", f"r{r+1} closes c{c+1} early", "", close(r, c)
        if rst == "await":
            if unsent:
                yield ("SendBody", f"r{r+1} sends its body on c{c+1}", "",
                       (amb, pool, conns, put(reqs, r, (c, rst, False)), budget))
            for sh, (parse, body) in RESP.items():
                for sur, cl in itertools.product((False, True), repeat=2):
                    d = f"c{c+1} <- {sh} surplus={sur} close={cl} request-body-unsent={unsent}"
                    if sh == "AMB" and f["RejectAmbiguous"]:
                        yield "Respond", d, "ambiguous-rejected", close(r, c)
                        continue
                    a = amb or sh == "AMB"
                    w = wire + body + (("X",) if sur else ())
                    o, m = owed or unsent, cl or (f["CloseOnSkippedBody"] and unsent)
                    if sh == "EMPTY":
                        tag, n = release(r, c, w, o, m, a)
                        if tag == "close:must" and unsent and not cl:
                            tag = "close:skipped-body"
                        yield "Respond", f"{d} => {tag}", tag, n
                    else:
                        yield ("Respond", d, "",
                               (a, pool, put(conns, c, (opened, used, w, o, m)),
                                put(reqs, r, (c, parse, False)), budget))
        elif rst != "until" and wire:
            n, w = parse_tok(rst, wire[0]), wire[1:]
            d = f"r{r+1} reads {wire[0]} on c{c+1}"
            if n == "err":
                yield "ReadBody", d + " => error, close", "client-body-error", close(r, c)
            elif n == "eof":
                tag, st = release(r, c, w, owed, must)
                yield "ReadBody", f"{d}, end of body => {tag}", f"{rst}-body-{tag}", st
            else:
                yield ("ReadBody", d, "", (amb, pool, put(conns, c, (opened, used, w, owed, must)),
                                           put(reqs, r, (c, n, unsent)), budget))
    if not f["GuardTimer"]:
        for c in sorted(set(pool)):
            if conns[c][0]:
                yield ("StaleTimer", f"stale timer closes pooled c{c+1}", "",
                       (amb, pool, put(conns, c, (False,) + conns[c][1:]), reqs, budget))


def server_next(s, f):
    amb, ph, sh, wire, own, parse, err, rc, ann = s

    def st(**k):
        d = dict(amb=amb, ph=ph, sh=sh, wire=wire, own=own, parse=parse, err=err, rc=rc, ann=ann)
        d.update(k)
        return tuple(d.values())

    tok = wire[0] if wire else "NONE"
    if ph == "head0":
        if sh == "AMB" and f["RejectAmbiguous"]:
            yield "SHead", "reject ambiguous framing", "server-ambiguous-400", st(ph="closed")
        else:
            yield "SHead", f"accept head, body {sh}", "", st(ph="handler", parse=REQ[sh][0], amb=sh == "AMB")
    elif ph == "handler":
        yield "SHandlerDone", "handler returns", "", st(ph="drain")
        if parse != "eof" and wire:
            n, eat = parse_tok(parse, tok), dict(wire=wire[1:], own=max(own - 1, 0))
            if n == "err":
                p = "eof" if parse == "trailer" else parse
                yield ("SHandlerRead", f"read {tok} throws, handler swallows it", "",
                       st(ph="drain", err=True, parse=p, **eat))
                yield ("SHandlerRead", f"read {tok} throws, handler propagates it", "",
                       st(ph="closed", err=True, parse=p, **eat))
            else:
                yield "SHandlerRead", f"handler reads {tok}", "", st(parse=n, **eat)
    elif ph == "drain":
        if f["LatchBodyError"] and err:
            yield "SDrain", "body error latched, close", "latched-error-close", st(ph="closed")
        elif not f["DrainBody"] or parse == "eof":
            yield "SDrain", "body treated as finished", "", st(ph="respond")
        else:
            n, eat = parse_tok(parse, tok), dict(wire=wire[1:], own=max(own - 1, 0))
            if n == "err":
                yield "SDrain", f"drain {tok} throws, close", "drain-error-close", st(ph="closed", err=True, **eat)
            else:
                yield "SDrain", f"drain {tok}", "drained" if n == "eof" else "", st(parse=n, **eat)
    elif ph == "respond":
        for h in (False, True):
            end = rc or (h and f["HonorResponseClose"])
            tag = "request-close" if rc else "response-close" if end else ""
            yield ("SRespond", f"response sent, Connection: close={h or rc}", tag,
                   st(ph="closed" if end else "head", ann=h or rc))
    elif ph == "head" and wire:
        yield ("SNext", f"next request parsed from {tok}", "keep-alive-second-request",
               st(ph="served2" if tok == "REQ" else "closed", wire=wire[1:]))


def successors(state, f):
    role, s = state
    for act, desc, tag, n in (client_next if role == "client" else server_next)(s, f):
        yield act, desc, tag, (role, n)


def finished(state):
    role, s = state
    if role == "server":
        return s[1] in ("closed", "served2")
    _, pool, conns, reqs, budget = s
    idle = all(q[0] < 0 for q in reqs)
    return idle and (budget == 0 or (not pool and all(n[1] for n in conns)))


# --- invariants -------------------------------------------------------------
def TypeOK(role, s):
    if role == "server":
        return 0 <= s[4] <= 5
    return len(s[1]) <= BOUNDS["PoolSize"] and 0 <= s[4] <= BOUNDS["MaxExchanges"]


def NoAmbiguousClTeAccepted(role, s):
    return not s[0]


def NoUnconsumedBodyReuse(role, s):
    if role == "server":
        return s[1] not in ("head", "served2") or s[4] == 0
    return all(not s[2][c][2] and not s[2][c][3] for c in s[1])


def NoDoubleCheckoutFromPool(role, s):
    if role == "server":
        return True
    held = [q[0] for q in s[3] if q[0] >= 0]
    return len(set(s[1])) == len(s[1]) and len(set(held)) == len(held) and not set(held) & set(s[1])


def ClosedConnNeverReused(role, s):
    if role == "server":
        return s[1] not in ("head", "served2") or not s[8]
    return (all(s[2][c][0] and not s[2][c][4] for c in s[1])
            and all(s[2][q[0]][0] for q in s[3] if q[0] >= 0))


def NoPoolLeak(role, s):
    if role == "server":
        return True
    held = {q[0] for q in s[3]}
    return all(not n[0] or c in s[1] or c in held for c, n in enumerate(s[2]))


INVARIANTS = [TypeOK, NoAmbiguousClTeAccepted, NoUnconsumedBodyReuse,
              NoDoubleCheckoutFromPool, ClosedConnNeverReused, NoPoolLeak]

WITNESSES = {"reused", "pooled", "close:must", "close:residue", "close:evict", "close:skipped-body",
             "ambiguous-rejected", "client-body-error", "cl-body-pooled", "trailer-body-pooled",
             "cl-body-close:residue", "trailer-body-close:must", "server-ambiguous-400",
             "latched-error-close", "drain-error-close", "drained", "request-close",
             "response-close", "keep-alive-second-request"}


def bfs(flags, only=None, stop=True):
    """Return (states, tags, actions, {invariant: shortest trace}, deadlocks).

    stop=True ends at the first violating state, reporting all it violates.
    """
    parent, queue = {}, deque()
    tags, acts, bad, dead = set(), set(), {}, 0
    for st in init_states():
        if only is None or only(st):
            parent[st] = None
            queue.append(st)
    while queue:
        st = queue.popleft()
        for inv in INVARIANTS:
            if inv.__name__ not in bad and not inv(*st):
                path, cur = [], st
                while parent[cur]:
                    cur, label = parent[cur]
                    path.append(label)
                bad[inv.__name__] = path[::-1]
        if bad and stop:
            return len(parent), tags, acts, bad, dead
        moved = False
        for act, desc, tag, n in successors(st, flags):
            moved = True
            acts.add(act)
            tags.add(tag)
            if n not in parent:
                parent[n] = (st, f"{act}: {desc}")
                queue.append(n)
        if not moved and not finished(st):
            dead += 1
    return len(parent), tags, acts, bad, dead


# --- parser mirrors ---------------------------------------------------------
def from_hex_str(h):
    """utils.cj Int64.fromHexStr; None means it throws."""
    if not h or any(c not in "0123456789abcdefABCDEF" for c in h):
        return None
    digits = h.lstrip("0")  # RFC 9112 7.1: any number of leading zeros
    if len(digits) > 16 or (len(digits) == 16 and int(digits[0], 16) > 7):
        return None
    n = 0
    for c in h:
        n = (n << 4) | int(c, 16)
    return n


def check_cl_and_te(cl, te):
    """utils.cj checkClAndTe over field-line lists; None means it throws."""
    if te:
        last = te[-1].split(",")
        if last[-1].strip() != "chunked":
            return None
        if any(v.strip() == "chunked" for v in last[:-1] + ",".join(te[:-1]).split(",")):
            return None
        return None if cl else ("chunked", None)
    if not cl:
        return ("none", None)
    first = cl[0].split(",")[0].strip()
    if not re.fullmatch(r"0|[1-9][0-9]*", first) or int(first) > 2**63 - 1:
        return None
    if any(v.strip() != first for line in cl for v in line.split(",")):
        return None
    return ("cl", int(first))


# --- source inspection ------------------------------------------------------
def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    return re.sub(r"(^|\s)//[^\n]*", r"\1", text)


def func_body(text, name):
    m = re.search(r"\bfunc\s+" + name + r"\s*\(", text)
    if not m:
        return None
    i = text.index("{", text.index(")", m.end()))
    depth = 0
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            return " ".join(text[i + 1:j].split())
    return None


FINDINGS = [
    ("H1-1", "CheckResidue", "NoUnconsumedBodyReuse", None,
     "http_client1_1.cj HttpEngine1.returnConn",
     "pools a connection without checking for unread response bytes; the next request on it "
     "parses those bytes as its own response"),
    ("H1-2", "CloseOnSkippedBody", "NoUnconsumedBodyReuse", None,
     "http_client1_1.cj ConnNode.sendRequestTimeout / sendRequestBodyTimeout",
     "a final response that arrives before the request body is sent suppresses the declared body, "
     "yet the connection is pooled; the server consumes the next request as that body"),
    ("H1-3", "LatchBodyError", "NoUnconsumedBodyReuse", None,
     "http_body.cj HttpChunkedBodyProvider.read / getRemainSize + http_server1_1.cj "
     "HttpEngineConn1.closeConn / consumeRequest",
     "a chunked framing error is not sticky and the server closeConn is a no-op; if the handler "
     "catches the exception, bytes of the malformed body are served as a new request"),
    ("H1-4", "HonorResponseClose", "ClosedConnNeverReused", None,
     "http_server1_1.cj HttpServer1.process / keepAlive",
     "only the request decides persistence; after a handler sends Connection: close the server "
     "keeps the socket open and serves further requests"),
]


def open_findings(src):
    """Which findings does this tree still have? None means the code moved."""
    client, server = src["http_client1_1.cj"], src["http_server1_1.cj"]
    ret, snd = func_body(client, "returnConn"), func_body(client, "sendRequestBodyTimeout")
    outer, closer = func_body(client, "sendRequestTimeout"), func_body(server, "closeConn")
    keep = func_body(server, "keepAlive")
    return {
        "H1-1": None if ret is None else "remainingData" not in ret,
        "H1-2": None if None in (snd, outer) else "shouldClose.store(true)" not in snd + outer,
        "H1-3": None if closer is None else closer == "()",
        "H1-4": None if keep is None else keep == "return request.isPersistent",
    }


class Report:
    def __init__(self):
        self.failures = 0

    def check(self, ok, text):
        print(f"[{'PASS' if ok else 'FAIL'}] {text}")
        self.failures += not ok


def check_identifiers(rep):
    tla = open(os.path.join(HERE, MODEL + ".tla"), encoding="utf-8").read()
    cfg = open(os.path.join(HERE, MODEL + ".cfg"), encoding="utf-8").read()
    code = re.sub(r"\(\*.*?\*\)", "", tla, flags=re.S)
    code = re.sub(r"\\\*[^\n]*", "", code)

    def names(kw, end):
        block = re.search(r"^" + kw + r"\b(.*?)^" + end, code, flags=re.S | re.M).group(1)
        return [x.strip() for x in block.split(",")]

    defs = set(re.findall(r"^([A-Za-z]\w*)(?:\([^)]*\))?\s*==", code, flags=re.M))
    nxt = re.search(r"^Next ==(.*?)^Spec ==", code, flags=re.S | re.M).group(1)
    consts = dict(re.findall(r"^CONSTANT (\w+) = (\w+)", cfg, flags=re.M))
    invs = re.findall(r"^INVARIANT (\w+)", cfg, flags=re.M)
    want = {k: str(v) for k, v in BOUNDS.items()}
    want.update({k: "TRUE" for k in FIXED})
    rep.check(f"MODULE {MODEL} " in tla and "SPECIFICATION Spec" in cfg, "module and specification names")
    rep.check(sorted(names("CONSTANTS", "VARIABLES")) == sorted(want), "constants: tla == python")
    rep.check(consts == want, "constant values: cfg == python")
    rep.check(names("VARIABLES", "cvars") == VARIABLES, "variables: tla == python")
    called = set(re.findall(r"\b([A-Z]\w+)\b", nxt)) & defs - {"Reqs", "Conns", "RespShapes", "Finished"}
    rep.check(called == set(ACTIONS), "actions: tla Next == python")
    rep.check(invs == [i.__name__ for i in INVARIANTS] and set(invs) <= defs, "invariants: tla, cfg == python")
    shapes = {k: set(re.findall(r'"(\w+)"', re.search(k + r"\s*== \{(.*?)\}", code).group(1)))
              for k in ("RespShapes", "ReqShapes")}
    rep.check(shapes == {"RespShapes": set(RESP), "ReqShapes": set(REQ)}, "message shapes: tla == python")


def show(trace):
    for i, step in enumerate(trace, 1):
        print(f"         {i}. {step}")


def shape_is(name):
    return lambda st: st[0] == "server" and st[1][2] == name


def check_model(rep):
    n, tags, acts, bad, dead = bfs(FIXED, stop=False)
    rep.check(not bad, f"fixed protocol: {n} distinct states, violations: {sorted(bad) or 'none'}")
    rep.check(n == TLC_DISTINCT_STATES, f"distinct states match TLC ({TLC_DISTINCT_STATES})")
    rep.check(dead == 0, "no deadlock")
    rep.check(WITNESSES <= tags, f"{len(WITNESSES)} witnesses reached, missing: {sorted(WITNESSES - tags) or 'none'}")
    rep.check(acts == set(ACTIONS) - {"StaleTimer"}, "every action enabled by the fixed protocol fires")

    controls = [(k, inv, None) for _, k, inv, _, _, _ in FINDINGS]
    controls += [("LatchBodyError", "NoUnconsumedBodyReuse", "BADSIZE"),
                 ("LatchBodyError", "NoUnconsumedBodyReuse", "BADTRAILER"),
                 ("RejectAmbiguous", "NoAmbiguousClTeAccepted", None),
                 ("HonorShouldClose", "ClosedConnNeverReused", None),
                 ("DrainBody", "NoUnconsumedBodyReuse", None),
                 ("GuardTimer", "ClosedConnNeverReused", None),
                 ("AtomicPop", "NoDoubleCheckoutFromPool", None)]
    traces = {}
    for flag, inv, shape in controls:
        _, _, _, bad, _ = bfs({**FIXED, flag: False}, shape_is(shape) if shape else None)
        where = f" [{shape}]" if shape else ""
        rep.check(inv in bad, f"negative control without {flag}{where}: expected {inv}, got {sorted(bad)}")
        traces.setdefault(flag, bad.get(inv, []))
    leaked = ("client", (False, (), ((True, True, (), False, False),), (IDLE, IDLE), 0))
    rep.check(not NoPoolLeak(*leaked), "negative control: NoPoolLeak rejects an orphaned open connection")

    n, _, _, bad, _ = bfs({**FIXED, **{k: False for k in MISSING}}, stop=False)
    rep.check(set(bad) == {"NoUnconsumedBodyReuse", "ClosedConnNeverReused"},
              f"1d65f0de profile: {n} states, violates exactly {sorted(bad)}")
    return traces


def check_parsers(rep):
    digits, ok = "0178fFgG+- x", True
    for size in range(0, 4):
        for t in itertools.product(digits, repeat=size):
            h = "".join(t)
            ok &= from_hex_str(h) == (int(h, 16) if re.fullmatch(r"[0-9a-fA-F]+", h) else None)
    for h in ("7" + "f" * 15, "8" + "0" * 15, "f" * 16, "0" * 16, "1" + "0" * 15, "0" * 17, "1" + "0" * 16,
              "0" * 40 + "7" + "f" * 15, "0" * 40 + "8" + "0" * 15):
        n = int(h, 16)
        ok &= from_hex_str(h) == (n if n < 2**63 else None)
    rep.check(ok, "chunk-size: strict hex only, never wraps Int64")

    cls = ["0", "1", "2", "01", "+1", "-1", "", "1,1", "1, 2", "1,", str(2**63 - 1), str(2**63)]
    tes = ["chunked", "gzip", "gzip, chunked", "chunked, gzip", "chunked,chunked", "Chunked", "chunked,"]

    def lists(vals):
        return [()] + [(v,) for v in vals] + list(itertools.product(vals, repeat=2))

    ok, count = True, 0
    for cl, te in itertools.product(lists(cls), lists(tes)):
        count += 1
        cv = [v.strip() for line in cl for v in line.split(",")]
        tv = [v.strip() for line in te for v in line.split(",")]
        cl_ok = len(set(cv)) == 1 and cv[0].isdigit() and str(int(cv[0])) == cv[0] and int(cv[0]) < 2**63
        te_ok = tv.count("chunked") == 1 and tv[-1] == "chunked"
        allowed = (not cl or cl_ok) and (not te or te_ok) and not (cl and te)
        ok &= (check_cl_and_te(cl, te) is not None) == allowed
    rep.check(ok, f"CL/TE: {count} header combinations, only unambiguous framing accepted")


def check_source(rep, stdx, traces):
    anchors = json.load(open(os.path.join(HERE, "anchors.json"), encoding="utf-8"))
    missing = []
    for a in anchors["anchors"]:
        path = os.path.join(stdx, a["file"])
        text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        missing += [f"{a['file']}:{s}" for s in a["symbols"] if not re.search(r"\b" + re.escape(s) + r"\b", text)]
    rep.check(anchors["suite"] == "tla/stdx_http1" and all(a["model"] == MODEL for a in anchors["anchors"])
              and not missing, f"anchors resolve, missing: {missing or 'none'}")
    files = ("http_client1_1.cj", "http_server1_1.cj", "http_body.cj", "utils.cj")
    if not all(os.path.isfile(os.path.join(stdx, HTTP, f)) for f in files):
        rep.check(False, "source files present")
        return
    src = {f: strip_comments(open(os.path.join(stdx, HTTP, f), encoding="utf-8").read()) for f in files}
    guards = {
        "fromHexStr bounds": ("utils.cj", "fromHexStr", "digits > 16 || (digits == 16 &&"),
        "checkClAndTe conflict": ("utils.cj", "checkClAndTe", "if (isChunked) { throw"),
        "returnConn shouldClose": ("http_client1_1.cj", "returnConn", "connNode.shouldClose.load()"),
        "returnConn lifeState CAS": ("http_client1_1.cj", "returnConn", "lifeState.compareAndSwap"),
        "pool pop under lock": ("http_client1_1.cj", "tryGetConnFromPool", "synchronized(connLock[index])"),
        "consumeRequest drain": ("http_server1_1.cj", "consumeRequest", "while (body.read(drainBuffer) > 0)"),
    }
    gone = [g for g, (f, fn, needle) in guards.items() if needle not in (func_body(src[f], fn) or "")]
    rep.check(not gone, f"modelled protections still in the source, missing: {gone or 'none'}")

    state = open_findings(src)
    rep.check(None not in state.values(), "finding probes locate their functions")
    for fid, flag, inv, _, where, text in FINDINGS:
        if state[fid]:
            print(f"[FIND] {fid} {where}\n         {text}\n         violates {inv}; shortest model trace:")
            show(traces[flag])
        else:
            print(f"[INFO] {fid} pattern no longer present in {where}; re-audit and update AUDIT.md")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stdx", metavar="DIR", help=f"cangjie-stdx tree (default {DEFAULT_STDX})")
    args = ap.parse_args()
    rep = Report()
    check_identifiers(rep)
    traces = check_model(rep)
    check_parsers(rep)
    stdx = args.stdx or DEFAULT_STDX
    if args.stdx or os.path.isdir(stdx):
        check_source(rep, stdx, traces)
    else:
        print(f"[SKIP] {stdx} not found, source checks not run")
    print("RESULT:", "PASS" if rep.failures == 0 else f"FAIL ({rep.failures})")
    return 1 if rep.failures else 0


if __name__ == "__main__":
    sys.exit(main())
