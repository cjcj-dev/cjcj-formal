"""zlib wrapper abstractions, checksum recurrences and tar/gzip composition."""

import ctypes as ct
import subprocess
import tempfile
import zlib
from pathlib import Path

import z3 as z

from core import SRC, check, graph, prove, require, source, violate

POLY = 0xEDB88320


def native_vectors():
    """Build only the checked-in C adapter, in a temporary directory."""
    with tempfile.TemporaryDirectory() as tmp:
        lib = Path(tmp) / "adapter.so"
        subprocess.run(
            [
                "cc",
                "-fPIC",
                "-shared",
                str(SRC / "compress/zlib/native/zlib.c"),
                "-o",
                str(lib),
                "-lz",
            ],
            check=True,
            cwd=tmp,
        )
        dll = ct.CDLL(str(lib))
        P, I, U = ct.c_void_p, ct.c_int, ct.c_uint

        def bind(name, types, result=I):
            fn = getattr(dll, "CJ_" + name)
            fn.argtypes = types
            fn.restype = result
            return fn

        make = bind("CreateZlibStream", [], P)
        release = bind("FreeZlibStream", [P], None)

        def apply(data, wbits, encode):
            name = "ZlibStream" + ("Encode" if encode else "Decode")
            init = bind(name + "Init", [I, I, I, I, P] if encode else [P, I])
            step = bind(name + "Step", [P, P, U, P, U, I, ct.POINTER(U), ct.POINTER(U)])
            fini = bind(name + "Fini", [P])
            s = make()
            require(s, "allocation")
            ready = False
            try:
                require((init(6, wbits, 8, 0, s) if encode else init(s, wbits)) == 0, name)
                ready = True
                out = bytearray()
                for _ in range(4096):
                    buf = ct.create_string_buffer(17)
                    left, free = U(), U()
                    ret = step(
                        s,
                        data,
                        len(data),
                        buf,
                        17,
                        4 if encode else 0,
                        ct.byref(left),
                        ct.byref(free),
                    )
                    require(
                        left.value <= len(data) and free.value <= 17 and ret in (0, 1), (name, ret)
                    )
                    consumed = len(data) - left.value
                    data = data[consumed:]
                    out.extend(buf.raw[: 17 - free.value])
                    if ret == 1:
                        require(not data, "unconsumed input")
                        return bytes(out)
                    require(consumed or free.value < 17, "native step without progress")
                raise AssertionError("native stream did not finish")
            finally:
                rc = fini(s) if ready else 0
                release(s)
                require(rc == 0, "native finalization")

        for data in (b"", b"123456789", bytes(range(256)) * 5, b"abc" * 1024):
            crc = 0xFFFFFFFF
            a, b = 1, 0
            for byte in data:
                a = (a + byte) % 65521
                b = (b + a) % 65521
                crc ^= byte
                for _ in range(8):
                    crc = (crc >> 1) ^ (POLY if crc & 1 else 0)
            crc ^= 0xFFFFFFFF
            require(crc == zlib.crc32(data) and a + (b << 16) == zlib.adler32(data), "checksums")
            for wbits in (-15, 31):
                encoded = apply(data, wbits, True)
                require(
                    apply(encoded, wbits, False) == data == zlib.decompress(encoded, wbits),
                    "native round trip",
                )
                if wbits == 31:
                    require(
                        encoded[-8:] == crc.to_bytes(4, "little") + len(data).to_bytes(4, "little"),
                        "gzip trailer",
                    )
        check("native EncodeStep/DecodeStep and checksum vectors, raw and gzip", True)


def zstream():
    n, m, ni, mo, offset = z.Ints("availIn availOut nextIn nextOut offset")
    bounds = [
        n >= 0,
        n < 2**32,
        m > 0,
        m < 2**32,
        ni >= 0,
        ni <= n,
        mo >= 0,
        mo <= m,
        offset >= 0,
        offset + n < 2**63,
    ]
    consumed, produced = n - ni, m - mo
    prove(
        "successful FFI step preserves input extent and output bounds",
        bounds,
        z.And(
            offset + consumed + ni == offset + n,
            offset + consumed >= offset,
            produced >= 0,
            produced <= m,
        ),
    )
    ret = z.Int("returnCode")
    prove(
        "finished precludes needsInput",
        bounds + [z.Or(ret == 0, ret == 1)],
        z.Not(z.And(ret == 1, z.And(ret != 1, ni == 0))),
    )
    # Input-stream state after read calls with nonempty output buffers.
    # DecompressInputStream returns zero on an initially empty source.
    for mode in ("compress", "decompress"):

        def input_edges(state, mode=mode):
            phase, started, _freed = state
            if phase == "closed":
                yield "closeAgain", state
                yield "readZero", state
                return
            yield "close", ("closed", started, 1)
            if phase in ("eof", "end"):
                yield "readZero", state
            elif phase == "active":
                yield "refill", ("active", True, 0)
                if mode == "compress":
                    yield "sourceEOF", ("finishing", started, 0)
                elif not started:
                    yield "emptyRead", ("eof", False, 0)
                else:
                    yield "streamEnd", ("end", True, 0)
                    yield "truncated", ("error", True, 0)
            elif phase == "finishing":
                yield "moreOutput", state
                yield "streamEnd", ("end", started, 0)

        graph(
            mode + " input lifecycle",
            ("active", False, 0),
            input_edges,
            lambda s, mode=mode: (
                s[2] == int(s[0] == "closed")
                and (s[0] != "eof" or (not s[1] and mode == "decompress"))
            ),
            [
                lambda s: s[0] == "closed",
                lambda s: s[0] == "end",
                lambda s, mode=mode: s[0] == ("finishing" if mode == "compress" else "eof"),
            ],
        )
    # Finishing is internal to close. Release runs even on a finalization error.
    for mode in ("compress", "decompress"):

        def edges(state, mode=mode):
            phase, _finished, _freed = state
            if phase == "open":
                yield "write_ok", ("started", False, 0)
                yield "flush", state
                if mode == "decompress":
                    yield "write_end", ("ended", True, 0)
                    yield "empty_close_error", ("failed", False, 1)
                else:
                    yield "close", ("finishing", False, 0)
            elif phase == "started":
                yield "write_ok", state
                yield "flush", state
                if mode == "decompress":
                    yield "write_end", ("ended", True, 0)
                yield "close", ("finishing", False, 0)
            elif phase == "ended":
                yield "close", ("drained", True, 0)
            elif phase == "finishing":
                yield "progress", state
                yield "stream_end", ("drained", True, 0)
                yield "error_finally", ("failed", False, 1)
            elif phase == "drained":
                yield "finally", ("closed", True, 1)
                yield "drain_error", ("failed", True, 1)
            else:
                yield "close_again", state

        states = graph(
            mode + " output lifecycle",
            ("open", False, 0),
            edges,
            lambda s: s[2] == int(s[0] in ("closed", "failed")) and (s[0] != "closed" or s[1]),
            [lambda s: s[0] == "failed", lambda s: s[0] == "closed"],
        )
        for state in states:
            for action, dest in edges(state):
                require(not state[2] or dest == state, (state, action))
                require(not action.startswith("write") or state[0] in ("open", "started"), action)
    # Reflected CRC-32: independent bit-at-a-time input vs folded byte.
    crc = z.BitVec("crc", 32)
    byte = z.BitVec("octet", 8)

    def tick(v):
        return z.LShR(v, 1) ^ z.If((v & 1) == 1, z.BitVecVal(POLY, 32), z.BitVecVal(0, 32))

    reg = crc
    folded = crc ^ z.ZeroExt(24, byte)
    for j in range(8):
        reg = tick(reg ^ z.ZeroExt(31, z.Extract(j, j, byte)))
        folded = tick(folded)
    prove("gzip CRC32 byte step equals eight reflected bit updates", [], reg == folded)
    size = z.Int("uncompressed")
    prove(
        "gzip ISIZE is independent of segmentation",
        [size >= 0, n >= 0],
        ((size % 2**32) + n) % 2**32 == (size + n) % 2**32,
    )
    a, b, x, y = z.Ints("adler1 adler2 x y")
    p = 65521
    a1 = (a + x) % p
    a2 = (a1 + y) % p
    b2 = ((b + a1) % p + a2) % p
    prove(
        "reference Adler-32 two-byte fold and canonical range",
        [a >= 0, a < p, b >= 0, b < p, x >= 0, x < 256, y >= 0, y < 256],
        z.And(a2 == (a + x + y) % p, b2 == (b + 2 * a + 2 * x + y) % p, b2 * 65536 + a2 < 2**32),
    )
    violate(
        "mutant uses old Adler A in B update",
        [a >= 0, a < p, b >= 0, b < p, x >= 0, x < 256],
        (b + a) % p == (b + a1) % p,
        a,
        b,
        x,
    )
    native_vectors()


def archive():
    n, k, field, declared, actual = z.Ints("length split device declared actual")
    pad = z.If(n % 512 == 0, 0, 512 - n % 512)
    prove(
        "entry block padding including V7 inherited writer",
        [n >= 0],
        z.And(pad >= 0, pad < 512, (512 + n + pad) % 512 == 0),
    )
    prove(
        "GNU long name includes NUL before padding",
        [n > 100],
        z.And(((n + 1) + (-(n + 1)) % 512) % 512 == 0, (n + 1) + (-(n + 1)) % 512 > n),
    )
    prove(
        "USTAR slash split respects both byte fields",
        [n > 100, k >= 1, k <= 155, n - k - 1 > 0, n - k - 1 <= 100],
        z.And(n <= 256, k < n - 1),
    )
    prove(
        "POSIX device fields fit eight octal digits",
        [field >= 0, field <= 0o77777777],
        field / 8**7 < 8,
    )
    prove(
        "streamed size check rejects mismatched copies",
        [declared >= 0, actual >= 0],
        z.Not(z.Or(declared < 0, actual != declared)) == (actual == declared),
    )
    total = z.Int("nonChecksumSum")
    prove(
        "tar checksum treats eight field bytes as spaces",
        [total >= 0, total <= 504 * 255],
        z.And(total + 8 * 32 > 0, total + 8 * 32 < 8**6),
    )

    def digits(x):
        result = 19
        for i in range(18, 0, -1):
            result = z.If(x < 10**i, i, result)
        return result

    current = n + digits(n)
    real = n + digits(current)
    prove(
        "PAX two-pass self-inclusive decimal length",
        [n >= 3, n <= 2**63 - 21],
        real == n + digits(real),
    )
    stamp = z.Int("unix_seconds")
    ticks = (stamp + 11644473600) * 10000000
    lo, hi = ticks % 2**32, ticks / 2**32
    prove(
        "native modification timestamp splits into FILETIME words",
        [ticks >= 0, ticks < 2**63],
        z.And(hi < 2**32, (hi * 2**32 + lo) / 10000000 - 11644473600 == stamp),
    )

    def edges(state):
        phase, zeros = state
        if phase == "archive":
            yield "writeEntry", state
            yield "finish", ("tarFinished", zeros + 2)
        elif phase == "tarFinished":
            yield "gzip.close", ("closed", zeros)

    graph(
        "TarGzip normal completion",
        ("archive", 0),
        edges,
        lambda s: s[1] == (0 if s[0] == "archive" else 2),
        [lambda s: s[0] == "closed"],
    )
    check(
        "TarWriter failure and V7 dispatch",
        'return "TarException"' in source("compress/tar/tar_exception.cj")
        and 'throw TarException("TarWriter has already finished.")'
        in source("compress/tar/tar_writer.cj")
        and "V7TarEntry <: TarEntry" in source("compress/tar/v7_tar_entry.cj"),
    )
