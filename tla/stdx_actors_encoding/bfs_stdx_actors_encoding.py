#!/usr/bin/env python3
"""Exhaustive bounded model checks for stdx at 1d65f0de. See AUDIT.md.

The actor state graph mirrors ActorsMailbox. Codec functions are byte-level
translations checked against separate standard-library oracles. No Cangjie
compiler, Java, network, or third-party Python package is required.
"""
import argparse
import base64
import binascii
import json
import re
import string
from collections import deque
from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path
from urllib.parse import quote, quote_plus, unquote, unquote_plus

HERE = Path(__file__).resolve().parent
MESSAGES = frozenset(range(1, 5))
OUTCOMES = ("Okay", "Exc", "Err", "Okay")
CAPACITY = 2
LIFE = ("open", "cancelling", "closed")


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


@dataclass(frozen=True)
class State:
    mode: str
    life: str = "open"
    submitted: frozenset = frozenset()
    queues: tuple = ((), ())
    owed: frozenset = frozenset()
    permits: int = 0
    reserved: bool = False
    running: tuple = ()
    history: tuple = ()
    result: tuple = ("Pending",) * 4
    completed: tuple = (0,) * 4

    @property
    def size(self):
        return sum(map(len, self.queues))

    @property
    def done(self):
        return {m for m in MESSAGES if self.completed[m-1] > 0}


def put(seq, index, value):
    return seq[:index] + (value,) + seq[index+1:]


def previous(m):
    return m - 1 if m in (2, 4) else 0


def level(s, m, fault):
    return int(s.mode == "priority" and (m > 2 or (fault == "mixed" and m == 2)))


def successors(s, fault):
    """All nonstuttering Next edges. Signal credits are interchangeable."""
    if s.life == "open":
        for m in sorted(MESSAGES - s.submitted):
            if previous(m) and previous(m) not in s.submitted - s.owed:
                continue
            i = level(s, m, fault)
            q = s.queues[i]
            if len(q) < CAPACITY:
                yield "Enqueue", m, replace(
                    s, submitted=s.submitted | {m}, queues=put(s.queues, i, q+(m,)),
                    owed=s.owed | {m} if s.mode == "priority" else s.owed)
        if not s.size and not s.owed:
            yield "Cancel", 0, replace(s, life="cancelling")
        if not s.running and not s.reserved and s.permits:
            yield "Acquire", 0, replace(s, permits=s.permits-1, reserved=True)
        if (not s.running or fault == "overlap") and (s.mode == "fifo" or s.reserved) and s.size:
            i = int(bool(s.queues[1]))
            q = s.queues[i]
            m, rest = (q[-1], q[:-1]) if fault == "lifo" else (q[0], q[1:])
            nxt = replace(s, queues=put(s.queues, i, rest), reserved=False)
            if fault != "drop":
                nxt = replace(nxt, running=s.running+(m,), history=s.history+(m,))
            yield "Start", m, nxt

    for m in sorted(s.owed):
        yield "Signal", m, replace(s, owed=s.owed-{m}, permits=s.permits+(fault != "miss"))
    if s.running:
        m = s.running[0]
        if s.result[m-1] == "Pending":
            yield "Return", m, replace(s, result=put(s.result, m-1, OUTCOMES[m-1]))
        elif fault != "stall":
            count = s.completed[m-1] + (2 if fault == "double" else 1)
            yield "Publish", m, replace(s, completed=put(s.completed, m-1, count),
                                        running=s.running[1:])
    elif s.life == "cancelling" and fault != "no-stop":
        yield "Stop", 0, replace(s, life="closed")


def TypeOK(s):
    return (s.mode in ("fifo", "priority") and s.life in LIFE and
            s.owed <= s.submitted <= MESSAGES and len(s.queues) == 2 and
            all(set(q) <= MESSAGES and len(q) <= CAPACITY for q in s.queues) and
            isinstance(s.reserved, bool) and s.permits in range(5) and
            set(s.history+s.running) <= MESSAGES and len(s.result) == len(s.completed) == 4 and
            set(s.result) <= set(OUTCOMES) | {"Pending"} and
            all(isinstance(c, int) and c >= 0 for c in s.completed))


def SingleTurnIsolation(s):
    return len(s.running) <= 1


def FifoMessageOrder(s):
    return all(not previous(m) or previous(m) in s.history[:i] for i, m in enumerate(s.history))


def PromiseCompletedOnce(s):
    return (len(set(s.history)) == len(s.history) and
            all(s.completed[m-1] <= 1 and
                (not s.completed[m-1] or s.result[m-1] == OUTCOMES[m-1]) and
                (m in s.history or s.result[m-1] == "Pending") for m in MESSAGES))


def NoLostSubmittedMessage(s):
    active, done = set(s.running), s.done
    return (s.submitted == set(s.queues[0]+s.queues[1]) | active | done and
            len(s.submitted) == s.size + len(s.running) + len(done) and
            set(s.history) == active | done and (s.life != "closed" or s.submitted == done))


def CreditBalance(s):
    if s.mode == "fifo":
        balanced = not (s.owed or s.permits or s.reserved or s.queues[1])
    else:
        balanced = s.size == s.permits + len(s.owed) + s.reserved
    return (balanced and not (s.reserved and s.running) and
            (s.life == "open" or not (s.size or s.owed)))


def rank(s):
    # Every real step advances a bounded counter. Acquiring reserves one
    # start, so Start advances the number removed even as it clears the reservation.
    return (2*len(s.submitted) - len(s.owed) + 2*(len(s.submitted) - s.size) + s.reserved +
            sum(r != "Pending" for r in s.result) + sum(s.completed) + LIFE.index(s.life))


def EventualDelivery(s, work):
    return s.done == s.submitted or work


def CancellationTerminates(s, work):
    return s.life != "cancelling" or work


INVARIANTS = (TypeOK, SingleTurnIsolation, FifoMessageOrder, PromiseCompletedOnce,
              NoLostSubmittedMessage, CreditBalance)
PROPERTIES = (EventualDelivery, CancellationTerminates)
WORK = {"Signal", "Acquire", "Start", "Return", "Publish", "Stop"}
ACTIONS = WORK | {"Enqueue", "Cancel"}


def witnesses(s, edges):
    if s.mode == "fifo" and s.size == CAPACITY and len(s.submitted) < 4:
        yield "backpressure"
    if s.mode == "priority" and s.size == 2*CAPACITY:
        yield "both queues full"
    if s.life == "cancelling" and s.running:
        yield "cancel in turn"
    if s.life == "closed" and s.done == MESSAGES:
        yield s.mode + " drained"
    if s.running and s.running[0] in s.owed:
        yield "start before own signal"
    if s.history[:3] == (1, 3, 2):
        yield "interleaved FIFO"
    for action, m, _ in edges:
        if action == "Start" and s.queues[0] and s.queues[1] and m > 2:
            yield "high first"
        if action == "Publish":
            yield s.result[m-1]


def bfs(fault=None):
    roots = [State("fifo"), State("priority")]
    pending = deque(roots)
    paths = {s: () for s in roots}
    covered, actions = {}, set()
    generated = len(roots)
    while pending:
        s = pending.popleft()
        path = paths[s]
        for check in INVARIANTS:
            if not check(s):
                return check.__name__, s.mode, path
        edges = list(successors(s, fault))
        # The strict rank on every nonstutter edge rules out real cycles.
        # Under WF(Work) an infinite stutter suffix is fair iff Work is
        # disabled. Submitted and completed sets must also be monotone.
        work = any(a in WORK for a, _, _ in edges)
        for check in PROPERTIES:
            if not check(s, work):
                return check.__name__, s.mode, path + ("stutter forever",)
        for name in witnesses(s, edges):
            covered.setdefault(name, path)
        stutter = not s.running and not s.size
        require(edges or stutter, ("deadlock", path))
        generated += len(edges) + stutter
        for a, m, t in edges:
            actions.add(a)
            require(rank(s) < rank(t) and s.submitted <= t.submitted and s.done <= t.done
                    and LIFE.index(s.life) <= LIFE.index(t.life), ("progress", a, path))
            if t not in paths:
                paths[t] = path + (f"{a}({m})" if m else a,)
                pending.append(t)
    expected = {"backpressure", "both queues full", "cancel in turn", "fifo drained",
                "priority drained", "start before own signal", "interleaved FIFO",
                "high first", *OUTCOMES}
    require(expected == set(covered), ("coverage", expected ^ set(covered)))
    require(actions == ACTIONS, ("actions", actions ^ ACTIONS))
    # Independently obtained with TLC, including both roots and explicit
    # timeout/terminal self-edges. A changed bound needs a fresh TLC run.
    require((len(paths), generated) == (664, 1295), ("TLC parity", len(paths), generated))
    print(f"[PASS] BFS {len(paths)} states, {generated} generated, {len(covered)} witnesses")
    print("       " + ", ".join(sorted(covered)))
    return None


def check_actors():
    failure = bfs()
    require(failure is None, failure)
    controls = {"overlap": "SingleTurnIsolation", "lifo": "FifoMessageOrder",
                "drop": "NoLostSubmittedMessage", "double": "PromiseCompletedOnce",
                "miss": "CreditBalance", "stall": "EventualDelivery",
                "no-stop": "CancellationTerminates", "mixed": "FifoMessageOrder"}
    for fault, expected in controls.items():
        failure = bfs(fault)
        require(failure and failure[0] == expected, (fault, failure))
        name, mode, path = failure
        print(f"[CONTROL] {fault} ({mode}) fails {name} via " + " -> ".join(path))


# Byte algorithms. Values outside their alphabets map to 0xff.
B64 = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
HEX = b"0123456789abcdef"
SPACE = b" \t\r\n"
SEXTET = bytes(B64.index(c) if c in B64 else 255 for c in range(256))
NIBBLE = bytes(HEX.index(c) if c in HEX else c-55 if 65 <= c <= 70 else 255
               for c in range(256))
HEX_TABLE = bytes(254 if c in SPACE else NIBBLE[c] for c in range(256))


def to_base64(raw):
    out = bytearray()
    for i in range(0, len(raw), 3):
        chunk = raw[i:i+3]
        a, b, c = chunk.ljust(3, b"\0")
        out.extend((B64[a >> 2], B64[(a & 3) << 4 | b >> 4],
                    B64[(b & 15) << 2 | c >> 6] if len(chunk) > 1 else 61,
                    B64[c & 63] if len(chunk) > 2 else 61))
    return bytes(out)


def from_base64(raw, strict_bits=True):
    if not raw:
        return b""
    if len(raw) & 3:
        return None
    digits = raw.translate(SEXTET)
    a, b, c, d = digits[-4:]
    if (a | b) & 0xC0:
        return None
    padding = 0
    if raw[-1] == 61:
        d = 0
        if raw[-2] == 61:
            if strict_bits and b & 15:
                return None
            padding, c = 2, 0
        else:
            if c & (0xC3 if strict_bits else 0xC0):
                return None
            padding = 1
    elif (c | d) & 0xC0:
        return None
    out = bytearray()
    for i in range(0, len(raw)-4, 4):
        x, y, z, w = digits[i:i+4]
        if (x | y | z | w) & 0xC0:
            return None
        out.extend(((x << 2 | y >> 4) & 255, (y << 4 | z >> 2) & 255, (z << 6 | w) & 255))
    out.append((a << 2 | b >> 4) & 255)
    if padding < 2:
        out.append((b << 4 | c >> 2) & 255)
    if not padding:
        out.append((c << 6 | d) & 255)
    return bytes(out)


def canonical_base64(raw):
    # validate=True alone permits nonzero pad bits on several Python versions.
    try:
        value = base64.b64decode(raw, validate=True)
    except (ValueError, binascii.Error):
        return None
    return value if base64.b64encode(value) == raw else None


def encode_hex(raw):
    return bytes(ch for x in raw for ch in (HEX[x >> 4], HEX[x & 15]))


def decode_hex(raw, allow_odd=False):
    if not raw:
        return b""
    if len(raw) < 2:
        return None
    digits = raw.translate(HEX_TABLE)
    out = bytearray()
    i = 0
    # Four pairs, then a pair at a time. Retry from the first unconsumed
    # pair when switching to the whitespace-aware scalar loop.
    for width in (8, 2):
        while i + width <= len(raw) and max(digits[i:i+width]) < 16:
            for j in range(i, i+width, 2):
                out.append(digits[j] << 4 | digits[j+1])
            i += width
    high = None
    for d in digits[i:]:
        if d < 16:
            if high is None:
                high = d
            else:
                out.append(high << 4 | d)
                high = None
        elif d != 254:
            return None
    if not out or (high is not None and not allow_odd):
        return None
    return bytes(out)


def reference_hex(raw):
    digits = raw.translate(None, SPACE)
    if raw and not digits:
        return None
    try:
        return binascii.unhexlify(digits)
    except binascii.Error:
        return None


def byte_words(alphabet, start, end):
    for length in range(start, end+1):
        for word in product(alphabet, repeat=length):
            yield bytes(word)


def check_binary():
    count = 0
    for alphabet, start, end in ((range(256), 0, 2), (b"\x00\x03\x0f\x40\x80\xff", 3, 6)):
        for raw in byte_words(alphabet, start, end):
            b, h = to_base64(raw), encode_hex(raw)
            require(b == base64.b64encode(raw) and from_base64(b) == raw, ("base64", raw))
            require(h == raw.hex().encode() and decode_hex(h) == decode_hex(h.upper()) == raw,
                    ("hex", raw))
            count += 1

    tails = 0
    for length in (2, 3):
        for digits in byte_words(B64, length, length):
            block = digits + b"=" * (4-length)
            require(from_base64(block) == canonical_base64(block), ("padding", block))
            tails += 1
    for candidate in byte_words(b"AQBE+/=!\n", 0, 4):
        require(from_base64(candidate) == canonical_base64(candidate), ("syntax", candidate))
    # Every possible byte at every position, including interior padding.
    for i, c in product(range(8), range(256)):
        raw = b"QUJDRA=="
        raw = raw[:i] + bytes([c]) + raw[i+1:]
        require(from_base64(raw) == canonical_base64(raw), ("interior", raw))

    for raw in byte_words(range(256), 0, 2):
        require(decode_hex(raw) == reference_hex(raw), ("pair", raw))
    for raw in byte_words(b"0Ff \t\r\n\v!", 0, 5):
        require(decode_hex(raw) == reference_hex(raw), ("whitespace", raw))
    for pos, c in product(range(17), range(256)):
        src = b"0123456789abcdef"
        raw = src[:pos] + bytes([c]) + src[pos:]
        require(decode_hex(raw) == reference_hex(raw), ("fallback", raw))
    for bad in (b"AB==", b"AAB="):
        require(canonical_base64(bad) is None and from_base64(bad, False) is not None,
                ("pad bit control", bad))
    require(reference_hex(b"00F") is None and decode_hex(b"00F", True) == b"\0", "odd control")
    print(f"[PASS] {count} binary round trips per codec, {tails} padded tails, syntax and fallback")
    print("[CONTROL] relaxed pad bits accept AB== and AAB=, ignoring a dangling nibble accepts 00F")


RESERVED = b"#$&+,/:;=?@"
SPECIAL = b"!'-.*()_~"
ALNUM = (string.ascii_letters + string.digits).encode()
SAFE = {"url": ALNUM + SPECIAL + RESERVED, "component": ALNUM + SPECIAL,
        "form": ALNUM + b"-._~"}
UPPER = HEX.upper()
MODES = tuple(SAFE)


def escape(text, mode):
    safe = SAFE[mode]
    out = bytearray()
    for c in text.encode():
        if c in safe:
            out.append(c)
        elif c == 32 and mode == "form":
            out.append(43)
        else:
            out.extend((37, UPPER[c >> 4], UPPER[c & 15]))
    return out.decode("ascii")


def unescape(text, mode, preserve=True):
    """Input is a valid String. Reject bad syntax and invalid escaped UTF-8."""
    raw = text.encode()
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] != 37:
            out.append(32 if mode == "form" and raw[i] == 43 else raw[i])
            i += 1
            continue
        start = len(out)
        while i < len(raw) and raw[i] == 37:
            if i+2 >= len(raw):
                return None
            hi, lo = NIBBLE[raw[i+1]], NIBBLE[raw[i+2]]
            if (hi | lo) & 0xF0:
                return None
            c = hi << 4 | lo
            if mode == "url" and preserve and c in RESERVED:
                # Preserve the original case of both digits. The ASCII '%'
                # also splits adjacent UTF-8 sequences.
                out.extend(raw[i:i+3])
            else:
                out.append(c)
            i += 3
        try:
            out[start:].decode("utf-8")
        except UnicodeDecodeError:
            return None
    return out.decode("utf-8")


def reference_escape(text, mode):
    if mode == "form":
        return quote_plus(text, safe="")
    return quote(text, safe="!'()*#$&+,/:;=?@" if mode == "url" else "!'()*")


BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
TRIPLE = re.compile(r"%([0-9A-Fa-f]{2})")


def reference_unescape(text, mode):
    if BAD_ESCAPE.search(text):
        return None
    if mode == "url":
        def protect(match):
            if chr(int(match[1], 16)) in "#$&+,/:;=?@":
                return "%25" + match[1]
            return match[0]
        text = TRIPLE.sub(protect, text)
    try:
        decoder = unquote_plus if mode == "form" else unquote
        return decoder(text, errors="strict")
    except UnicodeDecodeError:
        return None


def parse_form(query):
    data = {}
    for part in query.split("&"):
        if not part:
            continue
        k, _, v = part.partition("=")
        key, value = unescape(k, "form"), unescape(v, "form")
        if key is None or value is None:
            return None
        data.setdefault(key, []).append(value)
    return data


def check_url():
    count = 0
    for alphabet, bound in ((tuple(map(chr, range(128))), 2),
                            (tuple("a0%+/ #&=~!\x00é中😀"), 3)):
        for n in range(bound+1):
            for chars in product(alphabet, repeat=n):
                text = "".join(chars)
                for mode in MODES:
                    encoded = escape(text, mode)
                    require(encoded == reference_escape(text, mode) and
                            unescape(encoded, mode) == text, (mode, text, encoded))
                    # Lowercase percent digits normalize on re-encoding. A
                    # reserved raw delimiter in URL mode was never escaped.
                    low = TRIPLE.sub(lambda m: m[0].lower(), encoded)
                    require(escape(unescape(low, mode), mode) == encoded, ("normalize", mode, low))
                count += 1
    # Complete escaped octet pairs, including incomplete/overlong UTF-8.
    for a, b in product(range(256), repeat=2):
        text = f"%{a:02x}%{b:02X}"
        for mode in MODES:
            require(unescape(text, mode) == reference_unescape(text, mode), (mode, text))
    for raw in byte_words(range(128), 0, 2):
        text = "%" + raw.decode("ascii")
        for mode in MODES:
            require(unescape(text, mode) == reference_unescape(text, mode), ("percent", mode, text))
    for text in ("%c3é%A9", "%f0%9f%98%80", "%ED%A0%80", "%F4%90%80%80", "%C2%2f%80",
                 "中%41😀", "%25ab", "%2f%2B+", "%E0%80%80", "%é0", "%0中", "%E2+%AC"):
        for mode in MODES:
            require(unescape(text, mode) == reference_unescape(text, mode), (mode, text))
    parts = ["".join(p) for n in range(3) for p in product("a %=+&中", repeat=n)]
    for k, v in product(parts, repeat=2):
        key, value = escape(k, "form"), escape(v, "form")
        require(parse_form(f"{key}={value}&{key}=") == {k: [v, ""]}, ("form", k, v))
    require(parse_form("&&a=b=c&x&") == {"a": ["b=c"], "x": [""]}, "split on first =")
    require(unescape("%2f", "url", False) != reference_unescape("%2f", "url"), "reserved control")
    require(unescape("+", "component") != reference_unescape("+", "form"), "plus control")
    print(f"[PASS] {count} URL strings per mode, 65536 escaped pairs, {len(parts)**2} form pairs")
    print("[CONTROL] decoding reserved %2f or treating form + literally breaks the URL oracle")


def check_identifiers(tla, cfg):
    """Check the model, action/variable vocabulary, bounds and TLC selection."""
    tla = re.sub(r"\\\*[^\n]*", "", tla)
    require(re.search(r"----+\s+MODULE ActorsMailbox\s+----+", tla), "module")
    declarations = re.findall(r"^(\w+)(?:\([^)]*\))?\s*==", tla, re.M)
    names = {f.__name__ for f in INVARIANTS + PROPERTIES}
    required = names | ACTIONS | {"Init", "Next", "Work", "Spec", "vars"}
    require(all(declarations.count(name) == 1 for name in required), "TLA operator mismatch")
    fields = list(State.__dataclass_fields__)
    for pattern in (r"VARIABLES\s+([\w,\s]+?)\s+vars\s*==", r"vars\s*==\s*<<([^>]+)>>"):
        match = re.search(pattern, tla)
        require(match and re.findall(r"\w+", match[1]) == fields, "state variables")
    require("Messages == 1..4" in tla and "CONSTANT Capacity" in tla, "bounds")
    require('Outcome(m) == <<' + ", ".join(json.dumps(x) for x in OUTCOMES) + '>>[m]' in tla,
            "outcome mapping")
    work = tla.split("Work ==", 1)[1].split("Next ==", 1)[0]
    nxt = tla.split("Next ==", 1)[1].split("Spec ==", 1)[0]
    require(set(re.findall(r"\w+", work)) & ACTIONS == WORK, "Work actions")
    require(set(re.findall(r"\w+", nxt)) & (ACTIONS | {"Work"}) == {"Work", "Enqueue", "Cancel"},
            "Next actions")
    require(r"Spec == Init /\ [][Next]_vars /\ WF_vars(Work)" in tla, "Spec fairness")
    expected = {"SPECIFICATION Spec", f"CONSTANT Capacity = {CAPACITY}"}
    expected.update("INVARIANT " + f.__name__ for f in INVARIANTS)
    expected.update("PROPERTY " + f.__name__ for f in PROPERTIES)
    lines = [" ".join(line.split()) for line in cfg.splitlines() if line.strip()]
    require(set(lines) == expected and len(lines) == len(expected), "cfg mismatch")


def check_sources(root):
    manifest = json.loads((HERE / "anchors.json").read_text(encoding="utf-8"))
    require(manifest["suite"] == "tla/stdx_actors_encoding", "suite")
    sources = {}
    for a in manifest["anchors"]:
        rel = a["file"]
        require(a["repo"] == "cangjie-stdx" and rel.startswith("src/stdx/") and
                ".." not in Path(rel).parts and a["symbols"], rel)
        model = "ActorsMailbox" if "/actors/" in rel else Path(__file__).stem
        require(a["model"] == model, ("model", rel))
        src = (root / rel).read_text(encoding="utf-8")
        sources[Path(rel).name] = src
        for sym in a["symbols"]:
            require(re.search(r"\b" + re.escape(sym) + r"\b", src), (rel, sym))
    # Check critical literals and source ordering too. The independent
    # reference functions must not silently follow a changed alphabet.
    snippets = {
        "actors.cj": ["startActorLoop(mailbox)", "hasPendingCancellation", "mailbox.remove(",
                      "f()", "mailbox.add((this, fut.execute), priority)", "threadHandle.cancel()"],
        "actor_future.cj": ["func get(timeout:", "synchronized(mtx)", "cond.wait(timeout: d)",
                            "return tryGet()", "func execute()", "synchronized(mtx)",
                            "Okay(closure())", "Exc(e)", "Err(e)", "isReady.store(true)", "cond.notifyAll()"],
        "mailbox.cj": ["(SequentialDispatcher, () -> Unit)", "DEFAULT_MAILBOX_CAPACITY = 1000",
                       "queue.add(item)", "queue.remove(timeout)", "queue.add(item, priority)"],
        "priority_queue.cj": ["DEFAULT_NUM_OF_PRIORITIES = 10", "queuePool[priority - 1].add(item)",
                              "semaphore.signal()", "semaphore.wait(timeout)", "index = i",
                              "queuePool[index].remove()"],
        "semaphore.cj": ["cnt.fetchAdd(1)", "cond.notifyAll()", "while (cnt.load() == 0)",
                         "cond.wait(timeout:", "cnt.fetchSub(1)"],
        "actor_macro.cj": ["SequentialDispatcher(enableReceiverPriority:", "post<$retTy>", "priority: priority"],
        "macro_option.cj": ["DEFAULT_PRIORITY = 5", "val < 1 || val > 10"],
        "base64_string.cj": ['"' + B64.decode() + '="', "(n & 3)", "t1 & 0x0Fu8", "t2 & 0xC3u8",
                             "(d0 | d1 | d2 | d3) & 0xC0u8"],
        "hex_string.cj": ['"' + HEX.decode() + '"', "0xFEu8", "0xFFu8", "i + 7 < n",
                          "haveHigh || outIdx == 0"],
        "url_util.cj": ['"' + UPPER.decode() + '"', 'strToCharSet("-._~")',
                        'strToCharSet("[]ABCDEFabcdef")', "HOST = mergeCharSet([IPV4, IPV6, REG_NAME, ZONE])",
                        'strToCharSet("' + SPECIAL.decode() + '")', 'strToCharSet("' + RESERVED.decode() + '")',
                        "FORM_SAFE = urlByteTable(UNRESERVED)", "validateEscapeUtf8Span"],
        "url.cj": ["_rawPath = normalizePath(rawPath)", "_path = checkAndDecode(VALID_PATH, _rawPath)",
                   "encode(host, HOST, result)", "URL_SAFE", "COMPONENT_SAFE",
                   "changeComponent || !reserved[Int64(decodedByte)]", "case Some(p) where !p.isEmpty()"],
        "form.cj": ["decode(key, isQuery: true)", "decode(value, isQuery: true)",
                    "let safe = FORM_SAFE", "b == b' '", "buf[pos] = b'+'"]
    }
    require(set(sources) == set(snippets), "anchor files")
    for file, parts in snippets.items():
        offset = 0
        for part in parts:
            found = sources[file].find(part, offset)
            require(found >= 0, ("source drift", file, part))
            offset = found + len(part)
    print(f"[PASS] {len(sources)} source files, {sum(len(a['symbols']) for a in manifest['anchors'])} symbols")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdx", type=Path, default=Path("/tmp/wt_stdx_enc_log"),
                        help="root of the cangjie-stdx checkout")
    args = parser.parse_args()
    tla, cfg = [(HERE / ("ActorsMailbox." + ext)).read_text(encoding="utf-8") for ext in ("tla", "cfg")]
    check_identifiers(tla, cfg)
    for modified in ((tla.replace("Start ==", "Run =="), cfg),
                     (tla, cfg.replace("EventualDelivery", "UnknownProperty"))):
        try:
            check_identifiers(*modified)
        except AssertionError:
            continue
        raise AssertionError("missed identifier drift")
    print("[PASS] TLA+/cfg/Python identifiers and drift controls")
    check_sources(args.stdx)
    check_actors()
    check_binary()
    check_url()
    print("[PASS] bounded checks complete. See AUDIT.md for source findings and scope.")


if __name__ == "__main__":
    main()
