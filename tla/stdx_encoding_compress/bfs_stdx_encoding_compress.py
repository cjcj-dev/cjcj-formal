#!/usr/bin/env python3
"""Bounded in-memory logic models. No stdx runtime, filesystem or network inputs."""
from collections import deque
from functools import cache
from itertools import product
from math import isfinite
import re


def check(ok, witness):
    if not ok:
        raise AssertionError(witness)


def control(label, witness, correct, mutant):
    """A negative control passes only if the same input detects the changed rule."""
    check(correct != mutant, ("undetected mutation", label, witness))
    print(f"[NEG] {label} detected on {witness!r}")


def words(alphabet, limit):
    for n in range(limit + 1):
        for letters in product(alphabet, repeat=n):
            yield "".join(letters)


# RFC 8259 sections 2-7. The DOM additionally enforces Unicode scalar values.
WS = " \t\r\n"
ESC = dict(zip('"\\/bfnrt', '"\\/\b\f\n\r\t'))
SHORT = {v: "\\" + k for k, v in ESC.items() if k != "/"}
HEX4 = re.compile(r"[a-fA-F0-9]{4}")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


def quote(s, html):
    def encode(c):
        if c in SHORT:
            return SHORT[c]
        if ord(c) < 32 or ord(c) == 127 or (html and c == "&"):
            return f"\\u{ord(c):04x}"
        return c
    return '"' + "".join(map(encode, s)) + '"'


def read_string(s, i, allow_control=False):
    # i follows the opening quote. Consume both code units of a surrogate pair.
    out = []
    while i < len(s):
        c = s[i]
        i += 1
        if c == '"':
            return "".join(out), i
        if (ord(c) < 32 and not allow_control) or 0xD800 <= ord(c) <= 0xDFFF:
            raise ValueError
        if c != "\\":
            out.append(c)
            continue
        if i == len(s):
            raise ValueError
        code = s[i]
        i += 1
        if code in ESC:
            out.append(ESC[code])
            continue
        if code != "u" or not HEX4.match(s, i):
            raise ValueError
        unit = int(s[i:i+4], 16)
        i += 4
        if 0xD800 <= unit <= 0xDBFF:
            if not s.startswith("\\u", i) or not HEX4.match(s, i+2):
                raise ValueError
            low = int(s[i+2:i+6], 16)
            if not 0xDC00 <= low <= 0xDFFF:
                raise ValueError
            unit = 0x10000 + ((unit & 1023) << 10) + (low & 1023)
            i += 6
        elif 0xDC00 <= unit <= 0xDFFF:
            raise ValueError
        out.append(chr(unit))
    raise ValueError


def number(s, leading_zero=False):
    state = "start"
    for c in s:
        if "0" <= c <= "9":
            if state in ("start", "minus"):
                state = "zero" if c == "0" else "int"
            elif state in ("point", "fraction"):
                state = "fraction"
            elif state in ("e", "sign", "exponent"):
                state = "exponent"
            elif state == "zero" and not leading_zero:
                return False
        elif c == "-" and state == "start":
            state = "minus"
        elif c == "." and state in ("zero", "int"):
            state = "point"
        elif c in "eE" and state in ("zero", "int", "fraction"):
            state = "e"
        elif c in "+-" and state == "e":
            state = "sign"
        else:
            return False
    return state in ("zero", "int", "fraction", "exponent")


def fast_int(s):
    """Signed decimal fast path for a whole number token, None means fallback."""
    negative = s.startswith("-")
    digits = s[int(negative):]
    if not digits or (digits[0] == "0" and len(digits) > 1):
        return None
    value = 0
    for c in digits:
        if not "0" <= c <= "9" or value > (1 << 63) // 10:
            return None
        value = value * 10 + ord(c) - 48
        check(value < 1 << 64, s)
    if value >= (1 << 63) + negative:
        return None
    return -value if negative else value


def representable(s):
    """DOM range policy applied after the strict grammar check."""
    if not number(s):
        return False
    if any(c in s for c in ".eE"):
        return isfinite(float(s))
    return fast_int(s) is not None


def tokens(s, allow_control=False):
    i = 0
    while i < len(s):
        c = s[i]
        i += 1
        if c in WS:
            continue
        if c in "[]{}:,":
            yield c
        elif c == '"':
            _, i = read_string(s, i, allow_control)
            yield "s"
        else:
            start = i - 1
            while i < len(s) and s[i] not in WS + "[]{}:,":
                i += 1
            atom = s[start:i]
            if atom not in ("true", "false", "null") and not number(atom):
                raise ValueError
            yield "v"


def step(state, t, limit, trailing=False):
    stack, mode = state
    top = stack[-1:]  # empty at root
    if mode in ("value", "firstItem"):
        if t in "sv":
            return stack, "after"
        if t in "[{" and len(stack) < limit:
            return stack + t, "firstItem" if t == "[" else "firstKey"
    if mode in ("firstKey", "key") and t == "s":
        return stack, "colon"
    if mode == "colon" and t == ":":
        return stack, "value"
    if mode == "after" and t == "," and top:
        return stack, "key" if top == "{" else "value"
    if (top, t) in (("[", "]"), ("{", "}")):
        if mode in ("firstItem", "firstKey", "after") or (trailing and mode == "value"):
            return stack[:-1], "after"
    return None


START, DONE = ("", "value"), ("", "after")


def accepts(s, limit=100, trailing=False, allow_control=False):
    state = START
    try:
        for t in tokens(s, allow_control):
            state = step(state, t, limit, trailing)
            if state is None:
                return False
    except ValueError:
        return False
    return state == DONE


@cache
def grammar(n, depth):
    """Generate complete token words independently by recursive productions."""
    if n == 1:
        return {"v", "s"}
    if depth == 0 or n < 2:
        return set()
    if n == 2:
        return {"[]", "{}"}
    result = set()
    for left, key, right in (("[", "", "]"), ("{", "s:", "}")):
        budget = n - 2 - len(key)
        for size in range(1, budget + 1):
            tails = {""} if size == budget else {
                "," + other[1:-1] for other in grammar(budget-size+1, depth)
                if other.startswith(left) and len(other) > 2
            }
            for value in grammar(size, depth-1):
                result.update(left + key + value + tail + right for tail in tails)
    return result


def check_structure():
    depth = 4
    queue = deque([("", START)])
    accepted = set()
    edges = 0
    while queue:
        word, state = queue.popleft()
        check(len(state[0]) <= depth, word)
        if state == DONE:
            accepted.add(word)
        if len(word) == 10:
            continue
        for t in "[]{}:,sv":
            edges += 1
            nxt = step(state, t, depth)
            if nxt is not None:
                queue.append((word + t, nxt))
    expected = set().union(*(grammar(n, depth) for n in range(1, 11)))
    check(accepted == expected, next(iter(accepted ^ expected), None))
    for d in (0, 1, 99, 100, 101):
        for left, right in (("[", "]"), ('{"k":', "}")):
            s = left*d + "null" + right*d
            check(accepts(s) == (d <= 100), d)
    for ws in WS:
        check(accepts(ws.join(("", "{", '"x"', ":", "[", "true", ",", "-0.4E+7",
                               ",", "false", ",", "null", "]", "}", ""))), ws)
    for s in ("", " ", "true false", "nul", "NULL", "falsex", "1 2", "[1,]",
              '{"x":0,}', "{x:0}", '{"x" 1}', "[}", "[]{}", "0\v", "\f1", "1\u00a0"):
        check(not accepts(s), s)
    print(f"[PASS] JSON structure {edges} BFS edges, {len(accepted)} complete words")
    control("trailing comma", "[1,]", accepts("[1,]"), accepts("[1,]", trailing=True))
    deep = "["*101 + "]"*101
    control("depth off by one", "101 arrays", accepts(deep), accepts(deep, limit=101))


def check_strings():
    samples = list(map(chr, range(128))) + list(words('a"\\\n\x00&中😀', 4))
    for s, html in product(samples, (False, True)):
        encoded = quote(s, html)
        extra = sum(1 if b in b'\b\t\n\f\r"\\' else
                    5 if b < 32 or b == 127 or (html and b == 38) else 0
                    for b in s.encode())
        check(len(encoded.encode()) == 2 + len(s.encode()) + extra, (s, html))
        check(read_string(encoded, 1) == (s, len(encoded)), encoded)
        check(accepts("{" + encoded + ":" + encoded + "}"), encoded)
    for b in range(128):
        c = chr(b)
        check(accepts('"\\' + c + '"') == (c in ESC), b)
        check(accepts('"' + c + '"') == (b >= 32 and c not in '"\\'), b)
    for unit in range(65536):
        s = f'"\\u{unit:04x}"'
        if 0xD800 <= unit <= 0xDFFF:
            check(not accepts(s), s)
        else:
            check(read_string(s, 1) == (chr(unit), len(s)), s)
    for hi, lo in product((0xD800, 0xD83D, 0xDBFF), (0xDC00, 0xDE00, 0xDFFF)):
        s = f'"\\u{hi:04X}\\u{lo:04x}"'
        check(read_string(s, 1) == (chr(65536 + (hi-0xD800)*1024 + lo-0xDC00), len(s)), s)
    for s in ('"\\', '"open', r'"\u123"', r'"\u00g0"', r'"\uD800\u0041"',
              r'"\uDC00\uD800"', r'"\uD800\q"', r'"\uD800\uD800"'):
        check(not accepts(s), s)
    print(f"[PASS] JSON escapes 65536 code units, {2*len(samples)} writer cases")
    s = '"\n"'
    control("raw control", s, accepts(s), accepts(s, allow_control=True))


def check_numbers():
    cases = 0
    for s in words("01.eE+-", 6):
        check(number(s) == bool(NUMBER.fullmatch(s)), s)
        cases += 1
    for s in ("-0", "-10.23e-45", "0E+0", "1234567890", "1e309"):
        check(accepts(s), s)
    for s in ("+1", "0x1", "0b1", "0o1", "1.", "1e+", "NaN", "Infinity", "1_0", "١"):
        check(not accepts(s), s)
    for center in (0, 1 << 63, 1 << 64, 10**20):
        for i in range(center-32, center+33):
            for value in (i, -i):
                expected = value if -(1 << 63) <= value < (1 << 63) else None
                check(fast_int(str(value)) == expected, value)
    check(all(fast_int(s) is None for s in ("-", "01", "1.0", "1e3", "0x1")), "fallback")
    for s in ("1e308", "-1e-400", "-0.0", "9223372036854775808.0"):
        check(representable(s), s)
    for s in ("1e309", "-1e309", "9223372036854775808", "-9223372036854775809"):
        check(accepts(s) and not representable(s), s)
    print(f"[PASS] JSON numbers {cases} spellings and Int64 boundaries")
    control("leading zero", "01", number("01"), number("01", leading_zero=True))

# Byte codecs. The reference encoding groups a single big-endian bit string.
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
SEXTET = {c: i for i, c in enumerate(B64)}
HEX = "0123456789abcdef"
NIBBLE = {c: i for digits in (HEX, HEX.upper()) for i, c in enumerate(digits)}


def encode64(data):
    out = []
    for i in range(0, len(data), 3):
        chunk = data[i:i+3]
        a, b, c = chunk.ljust(3, b"\0")
        out.extend((B64[a >> 2], B64[((a & 3) << 4) | (b >> 4)],
                    B64[((b & 15) << 2) | (c >> 6)] if len(chunk) > 1 else "=",
                    B64[c & 63] if len(chunk) == 3 else "="))
    return "".join(out)


def decode64(text, canonical=True):
    if len(text) % 4:
        return None
    out = bytearray()
    for i in range(0, len(text), 4):
        block = text[i:i+4]
        pad = len(block) - len(block.rstrip("="))
        if pad > 2 or (pad and i + 4 != len(text)):
            return None
        a, b, c, d = (SEXTET.get(x, 255) for x in block[:4-pad] + "A"*pad)
        if (a | b | c | d) >= 64:
            return None
        if canonical and ((pad == 2 and b & 15) or (pad == 1 and c & 3)):
            return None
        out.append((a << 2) | (b >> 4))
        if pad < 2:
            out.append(((b << 4) | (c >> 2)) & 255)
        if pad == 0:
            out.append(((c << 6) | d) & 255)
    return bytes(out)


def encode_hex(data):
    return "".join(HEX[b >> 4] + HEX[b & 15] for b in data)


def decode_hex(text, drop_last=False):
    # Collapse the two fast loops into their common complete-pair action.
    out = bytearray()
    high = None
    for c in text:
        if c in WS:
            continue
        if c not in NIBBLE:
            return None
        if high is None:
            high = NIBBLE[c]
        else:
            out.append((high << 4) | NIBBLE[c])
            high = None
    if (high is not None and not drop_last) or (text and not out):
        return None
    return bytes(out)


def check_codecs():
    samples = 0
    for n in range(7):
        alphabet = range(256) if n <= 2 else (0, 1, 15, 16, 63, 64, 255)
        for data in map(bytes, product(alphabet, repeat=n)):
            b64, hx = encode64(data), encode_hex(data)
            pad = (-n) % 3
            bits = int.from_bytes(data, "big") << (2 * pad)
            ref = "".join(B64[(bits >> k) & 63] for k in range(8*n + 2*pad - 6, -1, -6))
            check(b64 == ref + "="*pad and len(b64) == 4*((n+2)//3), data)
            check(decode64(b64) == data, b64)
            check(hx == data.hex() and len(hx) == 2*n and decode_hex(hx) == data, hx)
            if n:
                check(decode_hex(" \t" + "\r".join(hx.upper()) + "\n") == data, hx)
            samples += 1
    # Every possible last significant sextet in both padded cases.
    for i, c in enumerate(B64):
        for prefix, tail, modulus in (("A", "==", 16), ("AA", "=", 4)):
            s = prefix + c + tail
            check((decode64(s) is not None) == (i % modulus == 0), s)
    for n in range(9):
        for letters in product("A=!", repeat=n):
            s = "".join(letters)
            valid = bool(re.fullmatch(r"(?:AAAA)*(?:AA==|AAA=)?", s))
            check((decode64(s) is not None) == valid, s)
    for b in range(256):
        c = chr(b)
        for i in range(8):
            s = "A"*i + c + "A"*(7-i)
            check((decode64(s) is not None) == (c in B64 or (i == 7 and c == "=")), s)
    for s in words("0aF \t=g", 5):
        clean = "".join(c for c in s if c not in WS)
        valid = not s or re.fullmatch(r"(?:[0-9a-fA-F]{2})+", clean)
        check(decode_hex(s) == (bytes.fromhex(clean) if valid else None), s)
    for c in "\v\f\u00a0":
        check(decode_hex("a" + c + "a") is None, c)
    print(f"[PASS] Base64 and Hex {samples} round trips each, padding and alphabet checks")
    for s in ("AB==", "AAB="):
        control("nonzero Base64 pad bits", s, decode64(s), decode64(s, canonical=False))
    control("lost odd hex nibble", "abc", decode_hex("abc"), decode_hex("abc", drop_last=True))


# Tar byte projection: regular files with octal fields, PAX and GNU metadata.
BLOCK = 512
ZERO = bytes(BLOCK)
SIZE = slice(124, 136)
SUM = slice(148, 156)


def octal(n, width):
    digits = f"{n:0{width-1}o}".encode()
    if n < 0 or len(digits) > width:
        raise ValueError
    return digits.ljust(width, b"\0")


def parse_octal(field):
    digits = field.strip(b"\0 ") or b"0"
    if not re.fullmatch(b"[0-7]+", digits):
        raise ValueError
    return int(digits, 8)


def seal(buf):
    buf[SUM] = b" " * 8
    digits = f"{sum(buf):06o}".encode()
    # encodeChecksumTo has a distinct seven-digit layout for large sums.
    buf[SUM] = b"0" + digits + b" " if digits[0] != 48 else digits + b"\0 "
    return bytes(buf)


def header(size, flag=b"0"):
    buf = bytearray(BLOCK)
    buf[0] = ord("a")
    buf[100:124] = octal(0o644, 8) + octal(0, 8)*2
    buf[SIZE] = octal(size, 12)
    buf[136:148] = octal(0, 12)
    buf[156:157] = flag
    buf[257:265] = b"ustar  \0" if flag in (b"L", b"K") else b"ustar\x0000"
    return seal(buf)


def record(payload, flag=b"0", extra_pad=False):
    gap = BLOCK - len(payload) % BLOCK
    padding = bytes(gap) if gap != BLOCK or extra_pad else b""
    return header(len(payload), flag) + payload + padding


def scan(raw, source_end=False, ignore_sum=False):
    """Return the payloads, or None on framing failure.

    Strict mode recognizes the writer's exact envelope. source_end changes
    only the stop test to the reader's checksum-field test.
    """
    pos = 0
    result = []
    while pos + BLOCK <= len(raw):
        buf = raw[pos:pos+BLOCK]
        if source_end and buf[SUM] == bytes(8):
            return result
        if buf == ZERO:
            return result if raw[pos:] == ZERO*2 else None
        try:
            size = parse_octal(buf[SIZE])
            checksum = parse_octal(buf[SUM])
        except ValueError:
            return None
        if not ignore_sum and checksum != sum(buf[:148]) + 8*32 + sum(buf[156:]):
            return None
        pos += BLOCK
        end = pos + size
        pos = end + (BLOCK - size % BLOCK) % BLOCK
        if pos > len(raw) or any(raw[end:pos]):
            return None
        result.append((buf[156:157], raw[end-size:end]))
    return None


def pax(key, value):
    suffix = b" " + key + b"=" + value + b"\n"
    provisional = len(suffix) + len(str(len(suffix)))
    return str(len(suffix) + len(str(provisional))).encode() + suffix


def parse_pax(data, source_eof=False):
    pos = 0
    result = []
    while pos < len(data):
        space = data.find(b" ", pos)
        if space < 0:
            # readPaxData stays in Length while consuming digits.
            return result if source_eof and data[pos:].isdigit() else None
        if not data[pos:space].isdigit():
            return None
        end = pos + int(data[pos:space])
        if end <= space + 2 or end > len(data) or data[end-1] != 10:
            return None
        key, sep, value = data[space+1:end-1].partition(b"=")
        if not sep:
            return None
        result.append((key, value))
        pos = end
    return result


def check_tar():
    sizes = (0, 1, 2, 510, 511, 512, 513, 1023, 1024, 1025)
    bodies = {n: bytes([n % 255 + 1])*n for n in sizes}
    archives = 0
    for depth in range(4):
        for ns in product(sizes, repeat=depth):
            raw = b"".join(record(bodies[n]) for n in ns) + ZERO*2
            blocks = 2 + sum(1 + (n+511)//512 for n in ns)
            check(len(raw) == BLOCK*blocks, ns)
            expected = [(b"0", bodies[n]) for n in ns]
            check(scan(raw) == scan(raw, source_end=True) == expected, ns)
            archives += 1
    for n in (*range(2049), 8**11-1, 8**11, 8**12-1):
        buf = header(n)
        check(len(buf) == BLOCK and parse_octal(buf[SIZE]) == n, n)
        check(parse_octal(buf[SUM]) == sum(buf[:148]+b" "*8+buf[156:]), n)
    for n in (-1, 8**12):
        try:
            header(n)
        except ValueError:
            continue
        raise AssertionError(("unrepresentable size", n))
    large = seal(bytearray([255])*BLOCK)
    check(len(large) == BLOCK and parse_octal(large[SUM]) == 504*255 + 8*32, "large sum")
    raw = record(b"x"*513) + ZERO*2
    for cut in range(len(raw)):
        check(scan(raw[:cut]) is None, ("truncation", cut))
    for i in range(BLOCK):
        corrupt = bytearray(raw)
        corrupt[i] ^= 1
        check(scan(corrupt) is None, ("checksum", i))
    bad = bytearray(header(0))
    bad[SIZE] = b"00000000008\0"
    check(scan(seal(bad) + ZERO*2) is None, "invalid octal with valid checksum")
    check(scan(header(0) + b"x" + bytes(511) + ZERO*2) is None, "unexpected block")
    bad = bytearray(raw)
    bad[BLOCK + 513] = 1
    check(scan(bad) is None, "nonzero writer padding")
    for n in range(1100):
        value = b"x"*n
        item = pax(b"path", value)
        data = item + pax(b"k", b"v=2")
        check(len(item) == int(item.split(b" ", 1)[0]), n)
        check(parse_pax(data) == [(b"path", value), (b"k", b"v=2")], n)
        metadata = record(data, b"x") + record(value + b"\0", b"L")
        check(scan(metadata + record(b"a") + ZERO*2) ==
              [(b"x", data), (b"L", value + b"\0"), (b"0", b"a")], n)
    for bad in (b"0 a=b\n", b"6 a=b", b"6 a=b!", b"6 abc\n", b"7 a=b\n", b"1", b" "):
        check(parse_pax(bad) is None, bad)
    print(f"[PASS] Tar {archives} archives, {len(raw)} cuts, 512 header bit flips, 1100 PAX lengths")
    bad = b"b" + raw[1:]
    control("skipped checksum", "name byte", scan(bad), scan(bad, ignore_sum=True))
    control("extra aligned padding", 512, scan(record(bodies[512]) + ZERO*2),
            scan(record(bodies[512], extra_pad=True) + ZERO*2))
    for bad, label in ((ZERO, "one end block"), (b"a" + ZERO[1:] + ZERO, "nonzero end block")):
        control("reader end test", label, scan(bad), scan(bad, source_end=True))
    bad = pax(b"a", b"b") + b"9"
    control("PAX trailing digits", bad, parse_pax(bad), parse_pax(bad, source_eof=True))


def check_source_edges():
    """Small projections of source branches that diverge from the reference rules."""
    # Compact writer visits an empty innermost array at zero-based depth d-1.
    def write_empty_chain(count, depth=0):
        if depth > 100:
            return None
        if count == 1:
            return "[]"
        child = write_empty_chain(count-1, depth+1)
        return None if child is None else "[" + child + "]"

    check(accepts(write_empty_chain(100)), "writer within bound")
    check(write_empty_chain(102) is None, "writer over bound")
    text = write_empty_chain(101)
    check(not accepts(text) and accepts(text, limit=101), "empty leaf")
    # A compact key uses appendEscape's default while a value inherits htmlSafe.
    check(quote("&", True) == r'"\u0026"' and quote("&", False) == '"&"', "key flag")
    # USTAR uses the left substring's length as the right slice's end.
    path = b"a/" + b"b"*99
    split = path.index(b"/")
    left = path[:split]
    check(split < 100 and len(path)-split-1 < 155, "source split guard")
    check(split+1 > len(left) and len(path[split+1:]) <= 100, "reversed slice")
    # mergePaxGlobalData charges the same key again on replacement.
    total = 0
    current = {}
    for value in (b"a", b"b"):
        total += len(b"k") - len(current.get(b"k", b"")) + len(value)
        current[b"k"] = value
    check(total == 3 and sum(len(k)+len(v) for k, v in current.items()) == 2, "PAX key")
    print("[PASS] Source edge witnesses for JSON writer and USTAR/PAX metadata")


if __name__ == "__main__":
    check_structure()
    check_strings()
    check_numbers()
    check_codecs()
    check_tar()
    check_source_edges()
    print("[PASS] All bounded invariants and negative controls")

