"""Independent specifications for arithmetic, encoding and parser steps.
Patterns here bind operands from the parsed token trees. A changed program
shape is an error, never a reason to silently substitute a weaker check.
"""

import re

import z3 as z

from syntax import expr, render
from vcgen import VC, State, compare, number


def bind(pat, text):
    found = re.search(pat, text)
    if not found:
        raise ValueError((pat, text[:250]))
    return found.groups()


def saturate(body):
    t = render(body)
    guards = re.findall(
        r"if\(b([<>]=?)0&&a([<>]=?)Int64\.(Max|Min)([-+])b\)\{return Int64\.(Max|Min)\}", t
    )
    (op,) = bind(r"return a([-+])b$", t)
    if len(guards) != 2:
        raise ValueError(t)
    x, y = z.BitVecs("x y", 64)
    lim = {"Min": -(1 << 63), "Max": (1 << 63) - 1}

    def run(oper):
        result = x + y if oper == "+" else x - y
        for sign, rel, threshold, minus, dst in reversed(guards):
            bound = lim[threshold] - y if minus == "-" else lim[threshold] + y
            take = z.And(compare(sign, y, 0), compare(rel, x, bound))
            result = z.If(take, z.BitVecVal(lim[dst], 64), result)
        return result

    wide = z.SignExt(1, x) + z.SignExt(1, y)
    spec = z.If(
        wide > lim["Max"],
        lim["Max"] + z.BitVecVal(0, 65),
        z.If(wide < lim["Min"], z.BitVecVal(lim["Min"], 65), wide),
    )
    return VC(
        [],
        z.SignExt(1, run(op)) != spec,
        z.SignExt(1, run("-")) != spec,
        [wide > lim["Max"], wide < lim["Min"], wide == 10],
        "signed saturation against 65-bit sum",
        "final add to subtract",
    )


def alignment(body):
    bias, d, m = map(int, bind(r"^\(n\+(\d+)\)/(\d+)\*(\d+)$", render(body)))
    x = z.BitVec("n", 64)

    def bad(b):
        out = z.UDiv(x + b, d) * m
        return z.Or(out & 7 != 0, z.ULT(out, x), z.UGT(out - x, 7))

    return VC(
        [z.ULE(x, 2**64 - 8)],
        bad(bias),
        bad(bias - 1),
        [x == 1],
        "UInt64 align up to 8 within representable domain",
        "decrement rounding bias",
    )


def hexpair(body):
    digits, shift, mask = bind(
        r'let digits="([0-9a-f]+)"let hi=digits\[Int64\(u>>(\d+)\)\]let lo=digits\[Int64\(u&(0x\w+)\)\]',
        render(body),
    )
    x = z.BitVec("u", 32)

    def bad(k):
        a = z.LShR(x, k)
        b = x & int(mask, 16)
        return z.Or(z.UGE(a, len(digits)), z.UGE(b, len(digits)), a * 16 + b != x)

    return VC(
        [z.ULE(x, 255)],
        bad(int(shift)),
        bad(int(shift) - 1),
        [x == 255],
        "hex lookup indices and byte reconstruction",
        "reduce shift count",
    )


def attr(body):
    cut, first, second, one, mod = map(
        int,
        bind(
            r"if\(index<(\d+)\)\{bits\[(\d)\]\}else\{bits\[(\d)\]\}return\(word&\((\d+)u64<<UInt64\(index%(\d+)\)\)\)!=0",
            render(body),
        ),
    )
    i = z.BitVec("index", 64)
    pair = z.BitVecs("lo hi", 64)
    spec = z.Extract(0, 0, z.LShR(z.Concat(pair[1], pair[0]), z.ZeroExt(64, i)))

    def bad(split):
        word = z.If(z.ULT(i, split), pair[first], pair[second])
        shift = z.URem(i, mod)
        return z.Or(z.UGE(shift, 64), ((word & (one << shift)) != 0) != (spec == 1))

    return VC(
        [z.ULT(i, 128)],
        bad(cut),
        bad(cut + 1),
        [i == 64],
        "128-bit attribute projection, modulo and shift bounds",
        "shift word boundary by one",
    )


def percent(body):
    rel, zero, q, r = bind(
        r'^if\(total([!=]=)(\d+)\)\{return"[^"]+"\}let q=part/(\w+) let r=part%(\w+)', render(body)
    )
    v = dict(zip(("part", "total"), z.BitVecs("part total", 64)))
    bad = z.Or(v[q] == 0, v[r] == 0)
    early = compare(rel, v["total"], int(zero))
    return VC(
        [],
        z.And(z.Not(early), bad),
        z.And(early, bad),
        [early, z.Not(early)],
        "UInt64 division and remainder nonzero divisors",
        "reverse zero return",
    )


def size_bytes(body):
    bound, op, width = bind(
        r"limit=Int64\(Int(\d+).Max\)if\(size([<>]=?)limit\).*?return None\}.*?Int(\d+)\(size\).writeBigEndian",
        render(body),
    )
    x = z.BitVec("size", 64)
    n = int(width)
    rejects = compare(op, x, 2 ** (int(bound) - 1) - 1)
    bad = z.SignExt(64 - n, z.Extract(n - 1, 0, x)) != x
    return VC(
        [x >= 0],
        z.And(z.Not(rejects), bad),
        z.And(rejects, bad),
        [z.Not(rejects)],
        "byte length >= 0 round-trips through signed wire width",
        "invert size rejection",
    )


def json_hex(body):
    t = render(body)
    (base,) = bind(r"value=value\*(\d+)\+digit offset\+\+", t)
    arms = re.findall(r"if\(c>=(\d+)&&c<=(\d+)\)\{UInt32\(c-(\d+)\)\}", t)
    if len(arms) != 3 or "else{error()}" not in t:
        raise ValueError(t)
    ch = z.BitVec("byte", 8)
    v = z.BitVec("value", 32)
    valid = z.Or(*[ch == ord(c) for c in "0123456789abcdefABCDEF"])
    ref = z.If(z.ULE(ch, 57), ch - 48, (ch | 32) - 87)

    def bad(mut):
        digit = z.BitVecVal(255, 8)
        for j, (lo, hi, delta) in reversed(list(enumerate(arms))):
            digit = z.If(
                z.And(z.UGE(ch, int(lo)), z.ULE(ch, int(hi))),
                ch - int(delta) - int(mut and j == 1),
                digit,
            )
        nextv = v * int(base) + z.ZeroExt(24, digit)
        return z.Or(
            (digit != 255) != valid,
            z.And(valid, z.Or(z.UGT(nextv, 65535), nextv != ((v << 4) | z.ZeroExt(24, ref)))),
        )

    return VC(
        [z.ULE(v, 4095)],
        bad(False),
        bad(True),
        [valid, z.Not(valid)],
        "JSON hex4 byte acceptance and 16-bit accumulator step",
        "change uppercase offset",
    )


def utf(body, inverse):
    t = render(body)
    op, limit, a, b = bind(r"if\(UInt32\(decoded\[0\]\)([<>]=?)(0x\w+?)u32\)\{(\d+)\}else\{(\d+)\}", t)
    cp = z.BitVec("unicode", 32)
    width = z.If(compare(op, cp, int(limit, 16), True), z.BitVecVal(int(a), 64), z.BitVecVal(int(b), 64))
    expected = z.If(z.UGE(cp, 0x10000), z.BitVecVal(2, 64), z.BitVecVal(1, 64))
    bytes_n = z.If(
        z.ULT(cp, 128),
        z.BitVecVal(1, 64),
        z.If(
            z.ULT(cp, 2048),
            z.BitVecVal(2, 64),
            z.If(z.ULT(cp, 65536), z.BitVecVal(3, 64), z.BitVecVal(4, 64)),
        ),
    )
    off, size, units, target = z.BitVecs("offset size units target", 64)
    # Valid String, Rune.fromUtf8 contract, and induction hypotheses
    # on entry to the non-newline step. String byte length is UInt32.
    pre = [
        z.ULE(cp, 0x10FFFF),
        z.Or(z.ULT(cp, 0xD800), z.UGT(cp, 0xDFFF)),
        off >= 0,
        off < size,
        size <= 0xFFFFFFFF,
        units >= 0,
        units <= off,
        off + bytes_n <= size,
    ]
    if inverse:
        (rel,) = bind(
            r"if\(offset\+decoded\[1\]([<>]=?)byteOffset\)\{throw .*?\}offset\+=decoded\[1\]units\+=if",
            t,
        )
        bind(r"if\(byteOffset<0\|\|byteOffset>bytes.size\)\{throw .*?while\(offset<byteOffset\)", t)
        pre.extend([off < target, target <= size])
        stop = compare(rel, off + bytes_n, target)
        overshoot = off + bytes_n > target
    else:
        (rel,) = bind(
            r"if\(units\+width([<>]=?)position.character\)\{throw .*?\}units\+=width offset\+=decoded\[1\]",
            t,
        )
        bind(r"while\(offset<bytes.size&&.*?if\(units==position.character\)\{return offset\}", t)
        pre.append(units < target)
        stop = compare(rel, units + width, target)
        overshoot = units + expected > target

    def bad(reject):
        return z.Or(
            reject != overshoot,
            width != expected,
            z.And(
                z.Not(reject),
                z.Or(
                    units + width > off + bytes_n,
                    units + width <= units,
                    off + bytes_n <= off,
                    off + bytes_n > size,
                ),
            ),
        )

    return VC(
        pre,
        bad(stop),
        bad(z.Not(stop)),
        [stop, z.Not(stop)],
        "UTF-8 byte / UTF-16 unit step, progress and split rejection",
        "reverse split test",
    )


def cli(body):
    t = render(body)
    first, incr, option, second, update = bind(
        r"while\(index([<>]=?)sysArgs.size\)\{let arg=sysArgs\[index\]index(\+\+|--)if\(let Some.*?if\(let Some\(value\)<-suffix\).*?continue\}if\((!?takesValue)\).*?continue\}if\(index([<>]=?)sysArgs.size\).*?argMap.add\(key,sysArgs\[index\]\)index(\+\+|--)continue",
        t,
    )
    i, n = z.BitVecs("index argc", 64)
    hit, suffix, need = z.Bools("matched suffix takesValue")
    j = i + (1 if incr == "++" else -1)
    request = z.And(hit, z.Not(suffix), need if option.startswith("!") else z.Not(need))

    def bad(has_next):
        take = z.And(request, has_next)
        out = z.If(take, j + (1 if update == "++" else -1), j)
        spec = z.And(hit, z.Not(suffix), need, n - i >= 2)
        return z.Or(i >= n, take != spec, z.And(take, z.Or(j < 0, j >= n)), out <= i, out > n)

    g = compare(second, j, n)
    return VC(
        [i >= 0, n >= 0, compare(first, i, n)],
        bad(g),
        bad(j <= n),
        [g, z.Not(g)],
        "CLI separate value consumption, cursor bounds and progress",
        "allow one-past-end value",
    )


def toml(body):
    t = render(body)
    comment, push, branch, table, target = bind(
        r"match\(c\)\{case (r'.')=>lex.push\(LEXSTATE\.(\w+)\)return LEXSTATE\.(\w+) case (r'.')=>return LEXSTATE\.(\w+)",
        t,
    )
    codes = {"LEXTOP": 1, "LEXCOMMENTSTART": 2, "LEXTABLESTART": 3}
    c = z.BitVec("c", 32)

    # One transition starting at the match, with an initially empty
    # auxiliary stack segment. Other input characters are outside this VC.
    def bad(test):
        dest = z.If(
            test,
            z.BitVecVal(codes[branch], 8),
            z.If(c == number(table), z.BitVecVal(codes[target], 8), z.BitVecVal(0, 8)),
        )
        saved = z.If(test, z.BitVecVal(codes[push], 8), z.BitVecVal(0, 8))
        return z.Or(
            z.And(c == 35, z.Or(dest != 2, saved != 1)), z.And(c == 91, z.Or(dest != 3, saved != 0))
        )

    g = c == number(comment)
    return VC(
        [z.Or(c == 35, c == 91)],
        bad(g),
        bad(z.Not(g)),
        [g, z.Not(g)],
        "TOML comment/table transition and saved lexer state",
        "invert comment case",
    )


SPECS = {
    "saturatingAdd": saturate,
    "align8": alignment,
    "byteHexDigits": hexpair,
    "flowAttr": attr,
    "percent": percent,
    "size2Bytes": size_bytes,
    "JsonReader.hex4": json_hex,
    "ProtocolOffset": lambda b: utf(b, False),
    "ProtocolPositionAt": lambda b: utf(b, True),
    "LexStateMachine.lexTop": toml,
}


def ascii_class(row, body, charset):
    state = State(row["signature"])
    c = state.value("c", 32)
    expected = z.Or(*(c == ord(ch) for ch in charset))
    guard = expr(body[1:] if body[0].word == "return" else body)
    result = state.branch(guard, z.BoolVal(True), z.BoolVal(False))
    return VC(
        [],
        result != expected,
        z.Not(result) != expected,
        [result, z.Not(result)],
        "Rune predicate against ASCII membership set",
        "negate classification result",
    )


def special(rel, row, b):
    if rel.endswith(("toml/char_util.cj", "hle/src/tool/type_parser.cj")):
        import string

        chars = {
            "isDigit": string.digits,
            "isAlpha": string.ascii_letters,
            "isOctal": string.octdigits,
            "isBinary": "01",
            "isHexadecimal": string.hexdigits,
            "isWhitespace": " \t",
            "isNL": "\r\n",
            "isBareKeyChar": string.ascii_letters + string.digits + "_-",
        }
        if row["qualified"] in chars:
            return ascii_class(row, b, chars[row["qualified"]])
    fn = SPECS.get(row["qualified"])
    if row["qualified"] == "getParseOption" and rel.endswith("/command/common.cj"):
        fn = cli
    if fn:
        return fn(b)
