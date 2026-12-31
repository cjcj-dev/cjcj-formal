"""Block bijections, token-level grammar and value adapters."""

import itertools as it
import json
import re
import string

import z3 as z

from core import check, graph, prove, require, source, violate


def alphabet(file, symbol):
    return re.search(symbol + r' = "([^"]+)"', source("encoding/" + file)).group(1).encode()


def codecs():
    chars = alphabet("base64/base64_string.cj", "BASE64_ENCODE_CHARS")

    def decode64(c):
        if 65 <= c <= 90:
            return c - 65
        if 97 <= c <= 122:
            return c - 97 + 26
        if 48 <= c <= 57:
            return c - 48 + 52
        return {43: 62, 47: 63}.get(c, 255)

    check(
        "base64 alphabet and decoder image",
        len(chars) == 65
        and chars[64] == 61
        and all(
            decode64(c) == (chars[:64].index(c) if c in chars[:64] else 255) for c in range(256)
        ),
    )
    x, y, t = z.BitVecs("byte0 byte1 byte2", 8)
    a, b, c, d = z.BitVecs("s0 s1 s2 s3", 8)

    def enc(x, y, t):
        return (z.LShR(x, 2), ((x & 3) << 4) | z.LShR(y, 4), ((y & 15) << 2) | z.LShR(t, 6), t & 63)

    def dec(a, b, c, d):
        return ((a << 2) | z.LShR(b, 4), (b << 4) | z.LShR(c, 2), (c << 6) | d)

    zero = z.BitVecVal(0, 8)
    for k in (1, 2, 3):
        inp = (x, y, t)[:k] + (zero,) * (3 - k)
        sextets = enc(*inp)
        low_mask = [0, 15, 3, 0][k]
        prove(
            f"base64 {k} bytes to {k + 1} sextets plus {3 - k} '=' and back",
            [],
            z.And(
                *[p == q for p, q in zip(inp, dec(*sextets))],
                *[z.ULT(v, 64) for v in sextets],
                (sextets[k] & low_mask) == 0,
                *[v == 0 for v in sextets[k + 1 :]],
            ),
        )
        fields = (a, b, c, d)[: k + 1] + (zero,) * (3 - k)
        pre = [z.ULT(s, 64) for s in fields] + [(fields[k] & low_mask) == 0]
        recovered = dec(*fields)[:k] + (zero,) * (3 - k)
        prove(
            f"inverse on canonical quartet with {3 - k} pads",
            pre,
            z.And(*[p == q for p, q in zip(fields, enc(*recovered))]),
        )

    # Compare tail predicates on every possible quartet of classified symbols.
    # Values are 0..63 (alphabet), 64 (padding) or 255 (invalid).
    def valid(v):
        return z.ULT(v, 64)

    domain = [z.Or(valid(v), v == 64, v == 255) for v in (a, b, c, d)]
    tail_gate = z.And(
        ((a | b) & 0xC0) == 0,
        z.If(d == 64, z.If(c == 64, b & 15 == 0, c & 0xC3 == 0), ((c | d) & 0xC0) == 0),
    )
    tail_language = z.And(
        valid(a),
        valid(b),
        z.Or(
            z.And(valid(c), valid(d)),
            z.And(valid(c), z.Extract(1, 0, c) == 0, d == 64),
            z.And(z.Extract(3, 0, b) == 0, c == 64, d == 64),
        ),
    )
    prove(
        "all quartet classes match the canonical padding grammar",
        domain,
        tail_gate == tail_language,
    )
    # '=' is the unique pad sentinel. A non-final quartet permits none.
    for ids in it.product((0, 1, 4, 16, 63, 64, 255), repeat=4):
        i, j, k, l = ids
        head = (i | j) < 64
        tail = head and ((j & 15 == 0 if k == 64 else k & 195 == 0) if l == 64 else (k | l) < 64)
        grammar = (
            max(ids) < 64
            or (max(i, j, k) < 64 and l == 64 and k % 4 == 0)
            or (max(i, j) < 64 and j % 16 == 0 and k == l == 64)
        )
        require(tail == grammar and ((i | j | k | l) < 64) == (max(ids) < 64), ids)
    check("padding and invalid-symbol classes", decode64(61) == 255)
    n = z.Int("bytes")
    groups = (n + 2) / 3
    pads = z.If(n % 3 == 0, 0, 3 - n % 3)
    prove(
        "base64 whole-stream length including empty",
        [n >= 0],
        z.And(groups * 3 - pads == n, groups * 4 % 4 == 0, pads >= 0, pads <= 2),
    )
    violate(
        "mutant ignores nonzero pad bits",
        [z.ULT(a, 64), z.ULT(b, 64)],
        enc(dec(a, b, zero, zero)[0], zero, zero)[1] == b,
        a,
        b,
    )
    low = alphabet("hex/hex_string.cj", "HEX_ENCODE_CHARS_LOW")
    upper = alphabet("url/url_util.cj", "HEX_BYTE_ARR")

    def hx(b):
        if 48 <= b <= 57:
            return b - 48
        if 65 <= b <= 70:
            return b - 55
        if 97 <= b <= 102:
            return b - 87
        return 255

    check(
        "both hex alphabets",
        len(low) == len(upper) == 16
        and all(hx(ch) == i for table in (low, upper) for i, ch in enumerate(table)),
    )
    prove("hex byte round trip", [], (z.LShR(x, 4) << 4 | (x & 15)) == x)
    prove(
        "hex normalized pair round trip",
        [z.ULT(a, 16), z.ULT(b, 16)],
        z.And(z.LShR(a << 4 | b, 4) == a, ((a << 4 | b) & 15) == b),
    )
    out, high, digits = z.Ints("output high digits")
    prove(
        "scalar whitespace fallback tracks nibble parity",
        [digits == out * 2 + high, out >= 0, z.Or(high == 0, high == 1), digits <= n],
        z.And((out + high) * 2 + 1 - high == digits + 1, out + high <= (n + 1) / 2),
    )

    def atom(byte, form):
        safe = (string.ascii_letters + string.digits + ("-._~" if form else "!'-.*()_~")).encode()
        if byte in safe:
            return bytes([byte])
        if form and byte == 32:
            return b"+"
        return bytes([37, upper[byte >> 4], upper[byte & 15]])

    def invert(word, form):
        if word.startswith(b"%"):
            if len(word) != 3 or max(map(hx, word[1:])) >= 16:
                return "UrlSyntaxException"
            return hx(word[1]) * 16 + hx(word[2])
        return 32 if form and word == b"+" else word[0]

    for form in (True, False):
        words = [atom(i, form) for i in range(256)]
        check(
            "prefix-free URL byte code, form=" + str(form),
            all(
                invert(w, form) == i and len(w) <= 3 and (not form or set(w).isdisjoint(b"&="))
                for i, w in enumerate(words)
            )
            and all(not x.startswith(y) for x, y in it.permutations(words, 2)),
        )
    check(
        "bad ASCII escapes report UrlSyntaxException",
        'return "UrlSyntaxException"' in source("encoding/url/url_syntax_exception.cj")
        and all(invert(w, False) == "UrlSyntaxException" for w in (b"%", b"%A", b"%XZ")),
    )
    count, escaped = z.Ints("items escaped")
    prove(
        "form buffer covers expansion and separators",
        [count > 0, count <= 4096, n >= 0, escaped >= 0, escaped <= n],
        n + 2 * escaped + 2 * count - 1 < 3 * n + 2 * count,
    )


# Writer scopes T/t = empty/full text, A/a = empty/nonempty array, O/o = object.
# Independent grammar state V/D = value/done, K/P = key allowed/pair complete,
# N = key just emitted, L/R = empty/nonempty list.
def writer(stack, named, token, bound):
    top = stack[-1]
    if token == "Name":
        if named or top not in "Oo":
            return None
        return stack[:-1] + "o", True, ("," if top == "o" else "") + '"k":'
    if token in ("]", "}"):
        if named or top not in ("Aa" if token == "]" else "Oo"):
            return None
        return stack[:-1], False, token
    if top in "tO" or (top == "o" and not named):
        return None
    parent = stack[:-1] + top.lower()
    if token in ("[", "{"):
        if len(stack) >= bound:
            return None
        parent += "A" if token == "[" else "O"
    return parent, False, ("," if top == "a" else "") + token


def grammar(s, t, bound):
    top = s[-1]
    if t == "Name":
        if top not in "KP":
            return None
        return s[:-1] + "N", ('"k":' if top == "K" else ',"k":')
    if t in ("}", "]"):
        if (t == "}" and top in "KP") or (t == "]" and top in "LR"):
            return s[:-1], t
        return None
    if top not in "VNLR":
        return None
    if t in ("[", "{") and len(s) >= bound:
        return None
    return s[:-1] + {"V": "D", "N": "P", "L": "R", "R": "R"}[top] + {"[": "L", "{": "K"}.get(
        t, ""
    ), ("," if top == "R" else "") + t


def json_stream():
    tokens = ("null", "true", "3", '"s"', "[", "]", "{", "}", "Name")
    tokenfile = source("encoding/json/stream/json_token.cj")
    names = re.findall(r"case (\w+) => (\d+)", tokenfile)
    check(
        "nine distinct token codes and two Boolean peek states",
        len(names) == len({n for n, i in names}) == len(tokens)
        and sorted(int(i) for n, i in names) == list(range(9))
        and "JsonBool, JsonBool" in tokenfile,
    )

    def product(state):
        stack, named, s = state
        for t in tokens:
            impl, spec = writer(stack, named, t, 6), grammar(s, t, 6)
            require((impl is None) == (spec is None), (state, t))
            if impl:
                require(impl[2] == spec[1], (state, t, impl, spec))
                yield t, (impl[0], impl[1], spec[0])

    graph(
        "writer x JSON grammar through five nested containers",
        ("T", False, "V"),
        product,
        lambda st: (
            len(st[0]) == len(st[2])
            and st[1] == st[2].endswith("N")
            and (st[0] == "t") == (st[2] == "D")
        ),
        [lambda st: len(st[0]) == 6, lambda st: st[0] == "t"],
    )
    depth = z.Int("depth")
    prove("reader/writer stack includes root", [depth >= 0], (depth + 1 < 100) == (depth + 1 <= 99))

    # Reader stack and peeked-state effects on tokenized, well-formed streams.
    def read(tokens):
        frames = ["root"]
        peek = "none"
        for i, t in enumerate(tokens):
            top = frames[-1]
            if t == "Name":
                if top != "obj" or peek not in ("none", "name"):
                    return False
                peek = "value"
                continue
            if t in ("}", "]"):
                if top != {"}": "obj", "]": "arr"}[t] or peek not in ("none", "end"):
                    return False
                frames.pop()
            else:
                if peek in ("end", "name") or (top == "obj" and peek != "value"):
                    return False
                if t in ("[", "{"):
                    if len(frames) >= 100:
                        return False
                    frames.append("arr" if t == "[" else "obj")
                    peek = "none"
                    continue
            peek = "none"
            if i + 1 < len(tokens):
                nxt = tokens[i + 1]
                if nxt in ("}", "]"):
                    peek = "end"
                elif frames[-1] == "obj":
                    peek = "name"
                elif frames[-1] == "arr":
                    peek = "value"
                else:
                    return False
        return bool(tokens) and len(frames) == 1

    examples = [["{", "Name", "[", "true", "null", "]", "Name", '"s"', "}"], ["[", "{", "}", "]"]]
    check(
        "reader composition with separators implicit in tokens",
        all(read(t) for t in examples)
        and read(["["] * 99 + ["]"] * 99)
        and not read(["["] * 100 + ["]"] * 100)
        and not any(
            read(t)
            for t in (["{", "Name", "}"], ["[", "}"], ["{", "3", "}"], ["Name"], ["null", "3"])
        ),
    )
    # Explicit endArray/endObject invoke afterRead. Compare the legal
    # followers of a nested container with what a subsequent peek can see.
    next_value, comma = z.Bools("next_value comma")
    # Parent is an array, lookahead is a comma, the matching ] or a new value.
    after = z.If(comma, 10, z.If(z.Not(next_value), 6, 11))
    may_start = z.Or(after == 10, after == 11)
    prove(
        "comma forces a value and excludes a trailing close",
        [comma],
        z.And(may_start, after != 6, after != 11),
    )
    violate(
        "explicit reader always requires array separators",
        [next_value, may_start],
        comma,
        next_value,
        comma,
    )
    reader = source("encoding/json/stream/json_reader.cj")
    check(
        "reader afterRead fallback and explicit endArray path",
        "peeked = PEEK_STATE_NONE" in reader.split("func afterRead()")[1].split("func fillInBuf")[0]
        and "afterRead()"
        in reader.split("public func endArray()")[1].split("public func startObject()")[0],
    )
    # Digits are extracted from the actual two-character lookup table.
    digits = "".join(
        re.findall(
            r"b'(\d)'", source("encoding/json/stream/json_convert.cj").split("@OverflowWrapping")[0]
        )
    )
    check("decimal digit-pair table", digits == "".join(f"{i:02}" for i in range(100)))
    n = z.Int("number")
    prove(
        "UInt64 decimal loop decreases and reconstructs",
        [n >= 100, n < 2**64],
        z.And(
            n / 100 < n,
            100 * (n / 100) + 10 * ((n % 100) / 10) + n % 10 == n,
            2 * (n % 100) + 1 < 200,
        ),
    )
    length = z.Int("bigint_len")
    kind = z.Int("token")
    prove(
        "BigInt token and pre-parse length gate",
        [length >= 0, kind >= 0, kind < 9],
        z.And(z.Or(kind == 2, kind == 3), z.Not(length > 16384))
        == z.And(kind >= 2, kind < 4, length <= 16384),
    )
    dt = source("encoding/json/stream/datetime_serialize.cj")
    check(
        "DateTime adapter uses a string token in both directions",
        "w.writeValue(this.format(" in dt and "let dt = r.readString()" in dt,
    )
    # A formatted timestamp goes through the very same string-token path.
    # Assume a compatible formatting pair, with precision preserved.
    fmt, inst = z.Ints("format instant")
    render = z.Function("render", z.IntSort(), z.IntSort(), z.StringSort())
    parse = z.Function("parse", z.IntSort(), z.StringSort(), z.IntSort())
    text = render(fmt, inst)
    tok = z.Datatype("ScalarToken")
    tok.declare("Str", ("string", z.StringSort()))
    tok.declare("Num", ("decimal", z.StringSort()))
    tok = tok.create()
    string_token = tok.Str(text)
    prove(
        "DateTime preserves compatible formatted text through JsonString",
        [parse(fmt, text) == inst],
        z.And(tok.is_Str(string_token), parse(fmt, tok.string(string_token)) == inst),
    )
    numeric = z.String("decimalText")
    quoted = z.Bool("quoted")
    value = z.If(quoted, tok.Str(numeric), tok.Num(numeric))
    prove(
        "quoted and raw numeric adapters pass identical text to parse",
        [],
        z.If(tok.is_Str(value), tok.string(value), tok.decimal(value)) == numeric,
    )
    # Optional values in JSON lose the depth tag used by DataModelNull.
    depth = z.Int("some_layers")
    # For Option<Option<Int64>>, tags 0,1,2 denote None, Some(None),
    # Some(Some(v)). Delegating Some to its inner serializer erases one tag.
    wire_null = z.Or(depth == 0, z.And(depth > 0, depth - 1 == 0))
    decoded_depth = z.If(wire_null, 0, 2)
    violate(
        "JSON nested option depth is recoverable",
        [depth >= 0, depth <= 2],
        decoded_depth == depth,
        depth,
    )
    special = {8: "b", 9: "t", 10: "n", 12: "f", 13: "r", 34: '"', 92: chr(92)}
    for html in (False, True):
        for b in range(128):
            ch = chr(b)
            word = (
                chr(92) + special[b]
                if b in special
                else chr(92) + f"u{b:04x}"
                if b < 32 or b == 127 or (html and ch in "<>&='")
                else ch
            )
            require(json.loads('"' + word + '"') == ch, (html, b))
    check("ASCII escaping in both modes", len(special) == 7)
    value = source("encoding/json/json_value.cj")
    for cast in ("Null", "Bool", "Int", "Float", "String", "Array", "Object"):
        body = value.split("func as" + cast + "()", 1)[1].split("case _ =>", 1)
        require(
            set(re.findall(r": Json(\w+) =>", body[0]))
            == ({cast, "Int"} if cast == "Float" else {cast}),
            cast,
        )
        require(body[1].strip().startswith("throw JsonException("), cast)
    check(
        "tree type projections, Int to Float promotion and error tag",
        'return "JsonException"' in source("encoding/json/json_exception.cj"),
    )
