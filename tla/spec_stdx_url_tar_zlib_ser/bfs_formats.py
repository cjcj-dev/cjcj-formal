"""Independent finite observations for comparison with every TLC state."""
from collections import deque
from functools import lru_cache
import json
import posixpath
import re
import tarfile
from urllib.parse import urlsplit, unquote

BAD = (-1,)
SEGMENTS = (None, "a", "", "%2E", "%2F", ".", "..", "%GG")
ARITY = {1: 7, 2: 7, 3: 3, 4: 5, 5: 7, 6: 7}


def remove_dots(path):
    """RFC 3986 section 5.2.4 input/output buffers, using literal slash."""
    out = ""
    while path:
        if path.startswith(("../", "./")):
            path = path.partition("/")[2]
        elif path.startswith("/./") or path == "/.":
            path = path[2:] or "/"
        elif path.startswith("/../") or path == "/..":
            path = path[3:] or "/"
            out = out.rpartition("/")[0]
        elif path in (".", ".."):
            path = ""
        else:
            end = path.find("/", 1 if path.startswith("/") else 0)
            if end < 0:
                return out + path
            out, path = out + path[:end], path[end:]
    return out


def url(tokens):
    path = "".join("/" + SEGMENTS[i] for i in tokens)
    if re.search("%(?![0-9a-fA-F]{2})", path):
        return BAD
    norm = remove_dots(path)
    parts = urlsplit("https://h" + norm + "?x=/../#.")
    if (parts.netloc, parts.path, parts.query, parts.fragment) != ("h", norm, "x=/../", "."):
        raise AssertionError(parts)
    if remove_dots(norm) != norm:
        raise AssertionError(("non-idempotent", path, norm))
    ids = tuple(SEGMENTS.index(x) for x in norm.split("/")[1:])
    if unquote(norm) != "".join("/" + unquote(SEGMENTS[i]) for i in ids):
        raise AssertionError(("decoded boundary", path))
    return (0, ids)


@lru_cache(None)
def tar_case(op):
    """Project real ustar blocks onto the checksum/size classes of TarStep."""
    name = {1: "dir/f", 2: "../f"}.get(op, "meta")
    h = tarfile.TarInfo(name)
    h.size = 1025 if op == 6 else 513 if op <= 2 else 12
    if op in (3, 4, 7):
        h.type = b"g" if op == 7 else b"x"
    block = bytearray(h.tobuf(tarfile.USTAR_FORMAT))
    if op == 5:
        block[0] ^= 1
    if block[257:265] != b"ustar\x0000":
        raise AssertionError("fixture magic")
    if int(block[148:154], 8) != sum(block[:148] + b" "*8 + block[156:]):
        return None
    size = int(block[124:135], 8)
    if size > 1024:
        return None
    return block[156:157], name, (512 + size + (-size % 512)) // 512


def tar(tokens):
    local = None
    uid = cursor = last = 0
    for a in tokens:
        entry = tar_case(a)
        if entry is None:
            return BAD
        flag, name, blocks = entry
        cursor += blocks
        if flag == b"g":
            uid = 1
        elif flag == b"x":
            local = "p" if a == 3 else "../p"
        else:
            effective = local or name
            local = None
            dest = posixpath.normpath(posixpath.join("/dest", effective))
            if posixpath.commonpath(("/dest", dest)) != "/dest":
                return BAD
            last = {"dir/f": 1, "p": 3}[effective]
    return (uid, {None: 0, "p": 3, "../p": 4}[local], cursor, last)


def stream(tokens, inflate):
    pending, sink = bytearray(), bytearray()
    end = closed = False
    for a in tokens:
        if a == 3 and closed:
            continue
        if closed or a == 5:
            return BAD
        if a in (1, 4):
            if end:
                return BAD
            pending.append(a)
            end = a == 4
        else:
            if a == 3:
                if inflate and not end:
                    return BAD
                closed = True
            sink.extend(pending)
            pending.clear()
    return (2 if closed else int(end), len(pending), len(sink))


def model(tokens, struct):
    # JSON is only a convenient independent carrier for this small alphabet.
    values = (None, None, False, -1, 1, 1.0, "1")
    if 7 in tokens:
        return BAD
    def identify(x):
        return next(i for i in range(1, 7) if type(x) is type(values[i]) and x == values[i])
    if struct:
        fields = json.loads(json.dumps({str(i % 2): values[i] for i in tokens}))
        return (0, *(identify(fields[k]) if k in fields else 0 for k in ("0", "1")))
    items = json.loads(json.dumps([values[i] for i in tokens]))
    return (0, tuple(map(identify, items)))


def explore(bound):
    if bound < 3:
        raise ValueError("Insufficient depth for PAX override and reset")
    queue = deque((k, ()) for k in ARITY)
    states = {}
    machines = {1: url, 2: tar, 3: lambda t: stream(t, False), 4: lambda t: stream(t, True),
                5: lambda t: model(t, False), 6: lambda t: model(t, True)}
    while queue:
        k, t = queue.popleft()
        states[k, t] = machines[k](t)
        if len(t) < bound:
            queue.extend((k, t+(a,)) for a in range(1, ARITY[k]+1))
    for k, arity in ARITY.items():
        results = [v for (m, _), v in states.items() if m == k]
        if len(results) != sum(arity**n for n in range(bound+1)) or not 0 < results.count(BAD) < len(results):
            raise AssertionError(("incomplete trace coverage", k))
    return states


def compare(actual, expected):
    if actual.keys() != expected.keys():
        raise AssertionError(("different reachable prefixes", next(iter(actual.keys() ^ expected.keys()))))
    for key, want in expected.items():
        got = actual[key]
        if got != BAD and want != got:
            raise AssertionError(("Soundness", key, got, want))
        if want != BAD and want != got:
            raise AssertionError(("Completeness", key, got, want))


def negative_controls(states):
    # Exercise both comparison branches independently for every machine.
    for k in ARITY:
        for wrong, why in ((False, "Soundness"), (True, "Completeness")):
            key = next(key for key, v in states.items()
                       if key[0] == k and key[1] and (v != BAD) == wrong)
            mutant = {key: BAD if wrong else states[k, ()]}
            try:
                compare(mutant, {key: states[key]})
            except AssertionError as exc:
                if exc.args[0][0] != why:
                    raise
            else:
                raise AssertionError(("missed mutation", k, why))
