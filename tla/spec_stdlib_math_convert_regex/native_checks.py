"""Exercise the actual C FFI from the selected checkout, linked with system PCRE2."""
import ctypes as c
import itertools
import math
from pathlib import Path
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from model_bfs import scan

ptr, size, string, u32 = c.c_void_p, c.c_size_t, c.c_char_p, c.c_uint32


class Compile(c.Structure):
    _fields_ = [("handle", ptr), ("error", c.c_int), ("offset", size)]


class Span(c.Structure):
    _fields_ = [("start", size), ("end", size), ("pairs", size)]


def require(ok, *detail):
    if not ok:
        raise AssertionError(detail)


def run(root, tmp, env):
    src = root / "stdlib/libs/std"
    lib = Path(tmp) / "native.so"
    subprocess.run(["gcc", "-std=c11", "-shared", "-fPIC", "-pthread", "-O1",
                    src/"convert/native/floatparse.c", src/"convert/native/string.c",
                    src/"regex/native/regex_match.c", "-lpcre2-8", "-Wl,-z,defs",
                    "-o", lib], cwd=tmp, env=env, check=True, timeout=60)
    api = c.CDLL(str(lib))

    def bind(name, result, *args):
        f = getattr(api, "CJ_"+name)
        f.restype = result
        f.argtypes = args
        return f

    for name, ty, exp, threshold in (("STRTOD", c.c_double, -1075, 309),
                                      ("STRTOF", c.c_float, -150, 39)):
        parse = bind(name+"_LEN", c.c_int32, string, size, c.POINTER(ty))
        for data, want in [(b"-0", -0.), (b"-0.000e9999", -0.), (b"1e-9999", 0.),
                           (f"-0x1p{exp}".encode(), -0.), (f"1e{threshold}".encode(), math.inf),
                           (b"-inf", -math.inf), (b"NaN", math.nan),
                           (b"18446744073709551616", float(2**64)),
                           (b"1.00000005960464477539062500001",
                            1+2**(-23) if ty == c.c_float else 1+2**(-24)),
                           *[(b"0"*n+b"1", 1.) for n in (510,511,512,1024)],
                           (b"1\0junk", None), (b"1e+", None), (b"", None)]:
            val = ty()
            ok = parse(data, len(data), c.byref(val))
            require(bool(ok) == (want is not None), name, data, ok)
            if ok:
                require((math.isnan(want) and math.isnan(val.value)) or
                        (val.value == want and math.copysign(1,val.value) == math.copysign(1,want)),
                        name, data, val.value, want)
    fmt = bind("FORMAT_Float64ToBuf", c.c_int64, c.c_double, c.c_ubyte, c.c_int32, ptr, c.c_int64)
    buf = c.create_string_buffer(1024)
    for val in (-0., -math.nan, math.nan, 65504., 1.7976931348623157e308):
        for prec in (0, 6, 350, 351):
            n = fmt(val, ord("f"), prec, buf, len(buf))
            if prec > 350:
                require(n == -1, "precision", prec)
                continue
            require(0 < n < len(buf) and len(buf.value) == n, "snprintf", val, n)
            if math.isnan(val):
                # C determines whether the sign of a NaN appears in raw bytes.
                raw = buf.value
                sign, body = raw[:1] if raw.startswith(b"-") else b"", raw.lstrip(b"-")
                require(body.lower() == b"nan" and sign+body.rjust(8-len(sign), b"0") ==
                        raw.zfill(8), "NaN zero pad", raw)
            else:
                require(buf.value.decode() == format(val, f".{prec}f"), val, prec)
    check_half()
    print("[PASS] native float fallback and formatting, 31,744 binary16 midpoint encodings")
    compile_code = bind("REGEX_Compile", None, string, size, u32, c.POINTER(Compile))
    cached = bind("REGEX_TryCompileCached", ptr, string, size, u32)
    free = bind("REGEX_FreeCode", None, ptr)
    caps = bind("REGEX_GetCaptureCount", u32, ptr)
    span = bind("REGEX_MatchSpan", c.c_int64, ptr, string, size, size, c.c_bool, c.POINTER(Span))
    batch = bind("REGEX_MatchBatch", c.c_int64, ptr, string, size, c.POINTER(size), ptr,
                 c.c_int64, c.POINTER(Span))
    count = bind("REGEX_Count", c.c_int64, ptr, string, size, size, size, ptr)

    def get(pat, opts=0):
        info = Compile()
        compile_code(pat, len(pat), opts, c.byref(info))
        require(info.handle and not info.error, pat, info.error)
        return info.handle

    def matches(handle, text):
        start, values = size(0), (Span*64)()
        while start.value <= len(text):
            old = start.value
            n = batch(handle, text, len(text), c.byref(start), None, -1, values)
            require(0 <= n <= 64 and start.value > old, "batch progress", old, n)
            for i in range(n):
                v = values[i]
                require(v.pairs == 1, "capture-free", v.pairs)
                yield v.start, v.end

    tests = 0
    for kind, pat in enumerate((b"a", b"a.", b"ab*", rb"\w+")):
        handle = get(pat)
        require(caps(handle) == 0, pat)
        hit = cached(pat,len(pat),0)
        require(hit == handle, "TLS",pat)
        free(hit)
        for text in itertools.chain(
                (bytes(seq) for n in range(5) for seq in itertools.product(b"ab_\n!", repeat=n)),
                [b"a"*1024, b"abbb"*70, b"a\x00b", "a中_b".encode(), b"a\na!"]):
            expected, cursor = [], 0
            while found := scan(text,cursor,kind):
                pair = found.pop()
                expected.append(pair)
                cursor = pair[1]
            result = list(matches(handle,text))
            require(result == expected, pat,text,result,expected)
            for end in (len(text), len(text)//2):
                require(count(handle,text,len(text),0,end,None) ==
                        sum(stop <= end for _,stop in expected), pat,text,end)
            first = Span()
            rc = span(handle,text,len(text),0,False,c.byref(first))
            require((rc == 1 and expected and (first.start,first.end) == expected[0])
                    or (rc == -1 and not expected), pat,text,rc)
            tests += 1
        free(handle)
    for pat, text, expected in [(b"(*UTF)(?:)", "中a".encode(), [(0,0),(3,3),(4,4)]),
                                (b"a\0b", b"ab", [(0,1)]), (b"", b"", [(0,0)])]:
        handle = get(pat)
        require(list(matches(handle,text)) == expected, pat,text)
        free(handle)
    capture = get(b"(a)")
    require(caps(capture) == 1, "capture gate")
    free(capture)
    for length in (256,257):
        pat = b"a"*length
        handle = get(pat)
        hit = cached(pat,length,0)
        require((hit == handle) if length == 256 else (hit is None), "pattern limit",length)
        if hit:
            free(hit)
        free(handle)

    # More keys than slots force eviction. Compare the same pattern under
    # two flag sets and keep caller handles alive during replacement.
    barrier = Barrier(4)
    def worker(w):
        original = get(b"cache")
        barrier.wait(timeout=5)
        for i in range(160):
            pat = f"key{(i+w)%80}z".encode()
            opts = 8 if (w+i//80)%2 else 0  # PCRE2_CASELESS
            handle = get(pat,opts)
            rc = span(handle,pat.upper(),len(pat),0,False,c.byref(Span()))
            require(rc == (1 if opts else -1), "flags",pat,opts,rc)
            free(handle)
        require(list(matches(original,b"cache")) == [(0,5)], "caller retain")
        free(original)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(worker,range(4)))
    print(f"[PASS] native PCRE2 span/batch/count vs scanner on {tests} cases, four cache workers")


def check_half():
    # Decode every midpoint using the source's binary64 bit slices. The final
    # interval uses the hypothetical next finite value 65536 at overflow.
    def half(i):
        return struct.unpack(">e", i.to_bytes(2, "big"))[0] if i < 31744 else 65536.
    for i in range(31744):
        mid = (half(i)+half(i+1))/2
        bits = int.from_bytes(struct.pack(">d",mid), "big")
        exp, frac = divmod(bits, 1 << 52)
        if exp >= 1009:
            require(exp <= 1038 and frac & 0x03ffffffffff == 0x020000000000, i)
            sig, power = 2048 | (frac >> 41), exp-1034
            lower = (exp-1008)*1024+(frac >> 42)
        else:
            shift = 1050-exp
            sig, tail = divmod(2**52+frac, 2**shift)
            require(not tail and sig&1, i)
            power, lower = -25, (sig-1)//2
        require(lower == i and math.ldexp(sig,power) == mid, i,mid,lower)
