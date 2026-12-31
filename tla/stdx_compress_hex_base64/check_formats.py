"""Executable models of stdx's byte loops, including rejection paths."""
from itertools import product

ALPHABET = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
HEX = b"0123456789abcdef"
WS = b" \t\r\n"
B64_TABLE = [255] * 256
HEX_TABLE = [255] * 256
for i, byte in enumerate(ALPHABET):
    B64_TABLE[byte] = i
for i, byte in enumerate(HEX):
    HEX_TABLE[byte] = HEX_TABLE[HEX.upper()[i]] = i
for byte in WS:
    HEX_TABLE[byte] = 254


def to64(raw):
    out = bytearray()
    for i in range(0, len(raw), 3):
        block = raw[i:i+3]
        a, b, c = block.ljust(3, b"\0")
        out.extend((ALPHABET[a >> 2], ALPHABET[(a & 3) << 4 | b >> 4],
                    ALPHABET[(b & 15) << 2 | c >> 6] if len(block) >= 2 else 61,
                    ALPHABET[c & 63] if len(block) == 3 else 61))
    assert len(out) == (len(raw)+2)//3*4
    return bytes(out)


def from64(data):
    n = len(data)
    if not n:
        return b""
    if n % 4:
        return None
    a, b, c, d = map(B64_TABLE.__getitem__, data[-4:])
    if (a | b) & 0xc0:
        return None
    pad = 0
    if data[-1] == 61:
        if data[-2] == 61:
            if b & 15:
                return None
            pad = 2
        elif c & 0xc3:
            return None
        else:
            pad = 1
    elif (c | d) & 0xc0:
        return None
    out = bytearray()
    for i in range(0, n, 4):
        x, y, z, w = map(B64_TABLE.__getitem__, data[i:i+4])
        if i < n-4 and (x | y | z | w) & 0xc0:
            return None
        out.append((x << 2 | y >> 4) & 255)
        if i < n-4 or pad < 2:
            out.append((y << 4 | z >> 2) & 255)
        if i < n-4 or not pad:
            out.append((z << 6 | w) & 255)
    assert len(out) == n//4*3-pad
    return bytes(out)


def tohex(raw):
    return bytes(HEX[d] for b in raw for d in (b >> 4, b & 15))


def fromhex(data):
    if not data:
        return b""
    out = bytearray()
    i = 0
    for width in (8, 2):
        while i+width <= len(data):
            group = [HEX_TABLE[c] for c in data[i:i+width]]
            if max(group) >= 16:
                break  # same pair is retried
            out.extend(group[j] << 4 | group[j+1] for j in range(0, width, 2))
            i += width
    high = None
    for ch in data[i:]:
        d = HEX_TABLE[ch]
        if d == 254:
            continue
        if d == 255:
            return None
        if high is None:
            high = d
        else:
            out.append(high << 4 | d)
            high = None
    assert len(out) <= len(data)//2
    return bytes(out) if out and high is None else None


def check_codecs():
    for n, enc in enumerate((b"", b"Zg==", b"Zm8=", b"Zm9v", b"Zm9vYg==",
                             b"Zm9vYmE=", b"Zm9vYmFy")):
        raw = b"foobar"[:n]
        assert to64(raw) == enc and from64(enc) == raw
    # All 1- and 2-byte tails, including every noncanonical alias.
    for length, mask in ((1, 15), (2, 3)):
        for x in range(1 << (8*length)):
            raw = x.to_bytes(length, "big")
            wire = to64(raw)
            assert from64(wire) == raw
            assert fromhex(tohex(raw)) == raw
            v = B64_TABLE[wire[length]]
            assert v & mask == 0
            for low in range(1, mask+1):
                bad = wire[:length] + bytes([ALPHABET[v | low]]) + wire[length+1:]
                assert from64(bad) is None
    # Exhaust quartet syntax classes, in final and interior position.
    for q in product(b"ABEQ/=\n!", repeat=4):
        group = bytes(q)
        for wire in (group, group+b"YQ==", b"Zm9v"+group):
            raw = from64(wire)
            if raw is not None:
                assert to64(raw) == wire
    for n in range(1, 16):
        if n % 4:
            assert from64(b"A"*n) is None
    for n in (0, 1, 2, 7, 8, 9, 10):
        for seq in product(b"F0 ", repeat=n):
            wire = bytes(seq)
            compact = wire.replace(b" ", b"").lower()
            raw = fromhex(wire)
            assert (raw is not None) == (not wire or bool(compact) and len(compact)%2 == 0)
            if raw is not None:
                assert tohex(raw) == compact
    for c in range(256):
        wire = b"0123456789" + bytes([c]) + b"ab"
        assert (fromhex(wire) is not None) == (c in WS)
        wire = b"0123456789" + bytes([c]) + b"a"
        assert (fromhex(wire) is not None) == (c in HEX + HEX.upper())
    assert fromhex(b"0 \tF\r\nff") == b"\x0f\xff"
    print("[PASS] Base64 all short tails, aliases and quartet syntax. Hex fast and scalar paths")


def octal(field):
    n = 0
    for b in field.strip(b" \0"):
        if not 48 <= b <= 55:
            raise ValueError("outside unsigned octal grammar")
        n = n*8 + b-48
    return n


def checksum(header):
    return sum(32 if 148 <= i < 156 else x for i, x in enumerate(header))


def pax_records(buf):
    """Length/Keyword/Value over ASCII. Return both source result and unparsed suffix."""
    state, pos, end = "Length", 0, 0
    records = {}
    for i, c in enumerate(buf):
        if state == "Length":
            if 48 <= c <= 57:
                continue
            if c != 32 or i == pos:
                raise ValueError
            end = pos + int(buf[pos:i])
            if end <= pos or end > len(buf):
                raise ValueError
            state, pos = "Keyword", i+1
        elif state == "Keyword":
            if i >= end-1:
                raise ValueError
            if c == 61:
                key = buf[pos:i]
                state, pos = "Value", i+1
        elif i >= end-1:
            if i != end-1 or c != 10:
                raise ValueError
            records[key] = buf[pos:i]
            state, pos = "Length", i+1
    if state != "Length":
        raise ValueError
    return records, buf[pos:]


def check_headers():
    assert octal(b"\0  \0") == 0 and octal(b" 0755\0 ") == 493
    for field in (b"8", b"1 2", b"09", b"a"):
        try:
            octal(field)
        except ValueError:
            continue
        raise AssertionError(field)
    # Exercise both encodeChecksumTo branches, including the high-value
    # leading zero + six digits + space layout accepted by parseOctal.
    for total in range(256, 128777):
        digits = f"{total:o}".encode()
        field = b"0"+digits+b" " if len(digits) == 6 else digits.zfill(6)+b"\0 "
        assert len(field) == 8 and octal(field) == total
    for flag, size in [(b"0", 0), (b"x", 12), (b"0", 511), (b"0", 512), (b"0", 513)]:
        h = bytearray(512)
        h[0:4], h[156:157], h[257:265] = b"file", flag, b"ustar\0" + b"00"
        h[124:136] = f"{size:011o}".encode()+b"\0"
        h[148:156] = f"{checksum(h):06o}".encode()+b"\0 "
        assert len(h) == 512 and octal(h[124:136]) == size
        assert octal(h[148:156]) == checksum(h)
        stored = octal(h[148:156])
        for i in range(512):
            h[i] ^= 1
            assert (stored == checksum(h)) == (148 <= i < 156)
            h[i] ^= 1
    assert pax_records(b"12 size=513\n13 mode=0755\n") == ({b"size": b"513", b"mode": b"0755"}, b"")
    for bad in (b"9 a=x\n", b"6 a=x!", b"6 abc\n", b"0 a=x\n", b"  a=x\n"):
        try:
            pax_records(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    print("[PASS] ustar/PAX octal fields, checksum layouts, block mutations and PAX records")
