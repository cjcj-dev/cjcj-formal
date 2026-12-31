"""Finite HPACK checks, including a QuickHuffman trie built from the stdx table."""
from collections import deque
from itertools import product
import re

I64_MAX = (1 << 63) - 1


def rejected(function, *args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError(("expected rejection", function.__name__, args))


def reduce_table(entries, target, newest=False):
    # Oldest first. Each identity is a pair of name and value byte lengths.
    size = sum(32 + a + b for a, b in entries)
    while size > target:
        a, b = entries[-1 if newest else 0]
        entries = entries[:-1] if newest else entries[1:]
        size -= 32 + a + b
    return entries, size


def apply_block(entries, cap, acknowledged_limit, block):
    """Decode leading resize instructions and one representative field byte.

    A reduced limit becomes binding on ACK. The current capacity and contents
    remain unchanged until the peer signals a compliant dynamic table size.
    """
    first = True
    pos = 0
    while pos < len(block):
        if block[pos] & 0xe0 == 0x20:
            if not first:
                raise ValueError("late size update")
            cap, used = decode_int(block[pos:], 5)
            if cap > acknowledged_limit:
                raise ValueError("unadvertised capacity")
            entries, _ = reduce_table(entries, cap)
            pos += used
        else:
            if cap > acknowledged_limit:
                raise ValueError("required update missing")
            assert block[pos] == 0x82  # static :method GET, no table mutation
            first = False
            pos += 1
    return entries, cap


def check_table(updates):
    fields = ((1, 0), (1, 1), (2, 0), (1, 32), (2, 99))
    caps = (0, 32, 33, 65, 67, 100, 128)
    root = (128, ())
    seen, todo = {root}, deque([root])
    while todo:
        cap, entries = todo.popleft()
        for new_cap, field in ([(c, None) for c in caps] + [(cap, f) for f in fields]):
            charge = 32 + sum(field) if field else 0
            live, size = reduce_table(entries, max(0, new_cap - charge))
            if field and charge <= new_cap:
                live += (field,)
                size += charge
            # Oracle: the longest suffix of the extended history that fits.
            # An oversized newest entry forces even the last suffix to be empty.
            history = entries + ((field,) if field else ())
            expected = next(history[k:] for k in range(len(history) + 1)
                            if sum(map(sum, history[k:])) + 32 * (len(history) - k) <= new_cap)
            assert live == expected and 0 <= size <= new_cap
            assert size == sum(map(sum, live)) + 32 * len(live)
            state = new_cap, live
            if state not in seen:
                seen.add(state)
                todo.append(state)
    # Same-size entries with distinct identities distinguish FIFO from LIFO.
    pair = (fields[1], fields[2])
    assert reduce_table(pair, 34)[0] == pair[1:]
    assert reduce_table(pair, 34, newest=True)[0] != pair[1:]
    assert any(len(entries) == 3 for _, entries in seen)
    # Feed the encoder's pending minimum and final SETTINGS sizes through
    # 5-bit HPACK prefixes. A later increase must not resurrect evicted fields.
    wire = b"".join(encode_int(n, 5, 0x20) for n in updates)
    field = bytes([0x82])
    assert apply_block(pair, 4096, 4096, wire + field) == ((), 4096)
    shrink = encode_int(34, 5, 0x20)
    assert apply_block(pair, 4096, 34, shrink + field) == (pair[1:], 34)
    rejected(apply_block, pair, 4096, 34, field)
    rejected(apply_block, pair, 4096, 33, shrink)
    rejected(apply_block, pair, 4096, 4096, field + shrink)
    print(f"[PASS] HPACK table: {len(seen)} reachable FIFO states, resize, oversize, LIFO control")


def encode_int(value, width, flags=0):
    mask = (1 << width) - 1
    result = bytearray([flags | min(value, mask)])
    if value >= mask:
        value -= mask
        while value >= 128:
            result.append(128 | (value & 127))
            value >>= 7
        result.append(value)
    return bytes(result)


def decode_int(block, width):
    mask = (1 << width) - 1
    value = block[0] & mask
    if value < mask:
        return value, 1
    shift = 0
    for pos in range(1, len(block)):
        byte = block[pos]
        part = byte & 127
        if shift >= 63 or part > (I64_MAX - value) >> shift:
            raise ValueError("Int64 overflow")
        value += part << shift
        if byte < 128:
            return value, pos + 1
        shift += 7
    raise ValueError("truncated")


def check_int():
    assert decode_int(bytes.fromhex("1f9a0a"), 5) == (1337, 3)
    for width in (4, 5, 6, 7):
        mask = (1 << width) - 1
        for byte in range(256):
            result = decode_int(bytes([byte, 1]), width)
            assert result == ((mask + 1, 2) if byte & mask == mask else (byte & mask, 1))
        for value in [0, mask - 1, mask, I64_MAX] + [
                mask + (1 << k) + d for k in range(0, 63, 7) for d in (-1, 0, 1)]:
            code = encode_int(value, width, 255 ^ mask)
            assert decode_int(code + b"\x80", width) == (value, len(code))
            if len(code) > 1:
                rejected(decode_int, code[:-1], width)
        rejected(decode_int, encode_int(I64_MAX + 1, width), width)
        rejected(decode_int, bytes([mask] + [128] * 9 + [0]), width)
    print("[PASS] HPACK integers: 4/5/6/7-bit prefixes, cursor, truncation and Int64 boundaries")


def huffman_codes(source):
    rows = re.findall(r"addChar\(root, (\d+), (0x[0-9a-fA-F]+), (\d+)\)", source)
    assert [int(row[0]) for row in rows] == list(range(256))
    codes = [format(int(code, 16), f"0{width}b") for _, code, width in rows]
    assert all(len(bits) == int(row[2]) for bits, row in zip(codes, rows))
    assert "EOS_LSB: UInt64 = 0x3f_ff_ff_ffu64" in source and "EOS_LEN: UInt64 = 30" in source
    codes.append("1" * 30)
    assert min(map(len, codes)) == 5 and max(map(len, codes)) == 30
    ordered = sorted(codes)
    assert not any(b.startswith(a) for a, b in zip(ordered, ordered[1:]))
    assert sum(1 << (30 - len(c)) for c in codes) == 1 << 30
    return codes


def build_trie(codes):
    # Byte fan-out as in QuickHuffman.addLeaf. Verify every fill slot.
    root = {}
    for symbol, bits in enumerate(codes):
        node = root
        while len(bits) > 8:
            node = node.setdefault(int(bits[:8], 2), {})
            bits = bits[8:]
        base = int(bits.ljust(8, "0"), 2)
        for offset in range(1 << (8 - len(bits))):
            assert base + offset not in node
            node[base + offset] = symbol, len(bits)
    return root


def quick_decode(root, data, limit=-1):
    # Keep the valid prefix right-aligned during refill. Lookups left-align it
    # and zero-fill the unused low bits of the source's UInt64 buffer.
    buffer = length = 0
    out = bytearray()

    def emit():
        nonlocal buffer, length
        aligned = buffer << (64 - length)
        node, used = root, 0
        while isinstance(node, dict):
            node = node[(aligned >> (56 - used)) & 255]
            used += 8
        symbol, tail = node
        used += tail - 8
        if symbol == 256 or used > length or len(out) == limit:
            raise ValueError("EOS, short prefix or output limit")
        out.append(symbol)
        length -= used
        buffer &= (1 << length) - 1

    for byte in data:
        while length > 56:
            emit()
        buffer = (buffer << 8) | byte
        length += 8
    while length:
        if not buffer and length % 5:
            raise ValueError("zero padding")
        if buffer == (1 << length) - 1:
            if length > 7:
                raise ValueError("excess padding")
            break
        emit()
    assert len(out) <= len(data) * 8 // 5
    return bytes(out)


def check_huffman(source):
    codes = huffman_codes(source)
    root = build_trie(codes)
    lookup = {code: i for i, code in enumerate(codes)}

    def reference(data):
        # Independent one-bit decoder, including the final EOS prefix rule.
        out = bytearray()
        prefix = ""
        for byte in data:
            for bit in f"{byte:08b}":
                prefix += bit
                if prefix in lookup:
                    symbol = lookup[prefix]
                    if symbol == 256:
                        return None
                    out.append(symbol)
                    prefix = ""
        return bytes(out) if prefix in ("1" * n for n in range(8)) else None

    for length in (0, 1, 2):
        for octets in product(range(256), repeat=length):
            data = bytes(octets)
            try:
                actual = quick_decode(root, data)
            except ValueError:
                actual = None
            assert actual == reference(data), data.hex()

    # All symbols in isolation and in one block spanning many refills.
    for raw in [bytes([i]) for i in range(256)] + [bytes(range(256))]:
        bits = "".join(codes[i] for i in raw)
        bits += "1" * (-len(bits) % 8)
        encoded = int(bits, 2).to_bytes(len(bits) // 8, "big")
        assert quick_decode(root, encoded, len(raw)) == raw
        rejected(quick_decode, root, encoded, len(raw) - 1)
    assert quick_decode(root, bytes.fromhex("f1e3c2e5f23a6ba0ab90f4ff")) == b"www.example.com"
    for bad in (b"\xff", b"\x00", b"\xff\xff\xff\xfc", b"\xff" * 9):
        rejected(quick_decode, root, bad)
    print("[PASS] Huffman: 257 prefix-free codes, 65,793 short blocks, refill, EOS and padding")
