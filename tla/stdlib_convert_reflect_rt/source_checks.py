"""Executable source models. No Cangjie execution, OS probes or native calls."""
from fractions import Fraction
from itertools import product
import math
import re
import struct

from bfs_convert_reflect_rt import check

BASE = "convert/base.cj"
PARSE = "convert/parsable.cj"
FORMAT = "convert/formattable.cj"
TIMER = "sync/timer.cj"
TYPE = "reflect/type_info_cjnative.cj"
UTIL = "reflect/utils.cj"
ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
MASK = (1 << 64)-1


class Evidence:
    def __init__(self, files):
        self.files = files
        self.count = 0

    def report(self, path, site, message, *, after="", requires=(), unless=()):
        """Locate evidence in the selected checkout. Fail closed on ambiguous locations."""
        source = self.files[path]
        offset = source.index(after)
        indent = re.match(r" *", source[source.rfind("\n", 0, offset)+1:])[0]
        body = source[offset:].split("\n"+indent+"}", 1)[0] if after else source
        if site not in body or not all(x in body for x in requires) or any(x in body for x in unless):
            return
        check(body.count(site) == 1, f"ambiguous site {site}")
        line = 1 + source.count("\n", 0, offset+body.index(site))
        print(f"[FIND] stdlib/libs/std/{path}:{line} {message}")
        self.count += 1


def decode(byte):
    n = (byte-48) & 255
    letter = ((byte | 32)-97) & 255
    return n if n <= 9 else letter+10 if letter <= 25 else 100


def parse(text, bits, signed, radix=None):
    if not text or (radix is not None and not 2 <= radix <= 36):
        return None
    neg = text.startswith("-")
    if (neg and not signed) or (text.startswith("+") and radix is None):
        return None
    if text[0] in "+-":
        text = text[1:]
    if radix is None:
        radix = 10
        if len(text) >= 2 and text[0] == "0":
            prefix = text[1].lower()
            if prefix in ("b", "o", "x"):
                radix = {"b":2,"o":8,"x":16}[prefix]
                text = text[2:]
            elif prefix not in "0123456789":
                return None
    limit = (1 << (bits-int(signed))) - 1 + int(neg)
    acc = 0
    need_digit = True
    for byte in text.encode():
        if byte == 95:
            if need_digit:
                return None
            need_digit = True
            continue
        digit = decode(byte)
        if digit >= radix or acc > limit//radix:
            return None
        acc *= radix
        if digit > limit-acc:
            return None
        acc += digit
        need_digit = False
    return None if need_digit else (-acc if neg else acc)


def render(x, r):
    v = abs(x)
    if v == 0:
        return "0"
    chars = []
    while v:
        if r & (r-1) == 0:
            digit = v & (r-1)
            v >>= r.bit_length()-1
        else:
            q = v//r
            digit, v = v-q*r, q
        chars.append(ALPHABET[digit])
    return ("-" if x < 0 else "") + "".join(reversed(chars))


def eight_digits(data):
    word = int.from_bytes(data, "little")
    digits = (word-0x3030303030303030) & MASK
    if (digits | (word+0x4646464646464646)) & 0x8080808080808080:
        return None
    pairs = ((digits * 2561) >> 8) & 0x00ff00ff00ff00ff
    quads = ((pairs * 6553601) >> 16) & 0x0000ffff0000ffff
    return (quads & 0xffff)*10000 + (quads >> 32)


def integer_checks(files):
    limits = {k:int(v, 16) for k,v in re.findall(
        r"const MAXVAL_(U?I\d+): UInt64 = (0x[\dA-F_]+)", files[BASE])}
    for b in range(256):
        ch = chr(b).lower()
        check(decode(b) == (ALPHABET.index(ch) if ch in ALPHABET else 100), b)
    for pos, byte in product(range(8), range(256)):
        data = bytearray(b"90901234")
        data[pos] = byte
        check(eight_digits(data) == (int(data) if data.isdigit() else None), data)
    decimal = files["core/string_builder.cj"]
    check('"' + ''.join(f'{n:02}' for n in range(100)) + '"' in decimal, "digit pairs")
    check('"-0-1-2-3-4-5-6-7-8-9"' in decimal, "negative lookup")
    checks = 0
    for bits, signed in product((8,16,32,64), (True,False)):
        name = ("I" if signed else "UI")+str(bits)
        hi = 2**(bits-signed)-1
        lo = -hi-1 if signed else 0
        check(limits[name] == hi, name)
        if signed:
            check(f"MAXABSVAL_{name}: UInt64 = MAXVAL_{name} + 1" in files[BASE], name)
        call = (f"fastParseSignedCore(data, MAXVAL_{name}, MAXABSVAL_{name}, " if signed
                else f"fastParseUnsignedCore(data, MAXVAL_{name}, ")
        check(files[PARSE].count(call+str(len(str(hi)))+")") == 2, name+" fast bounds")
        check(files[PARSE].count(f"getBaseInfosWithRadix(TypeBase.{name},") == 2, name)
        for radix in range(2,37):
            cases = set(range(lo-1,hi+2)) if bits == 8 else {lo-1,lo,lo+1,-1,0,1,hi-1,hi,hi+1}
            for x in cases:
                word = render(x,radix)
                sign, digits = ("-",word[1:]) if x < 0 else ("",word)
                expected = x if lo <= x <= hi else None
                check(int(word,radix) == x, word)
                for text in (word, sign+"0"+digits.upper(), (sign or "+")+"_".join(digits)):
                    check(parse(text,bits,signed,radix) == expected,(name,radix,text))
                    checks += 1
                if radix in (2,8,10,16):
                    prefix = {2:"0b",8:"0O",10:"",16:"0X"}[radix]
                    check(parse(sign+prefix+digits,bits,signed) == expected,(name,word))
    for text, radix, expected in [
            ("",10,None), ("+",10,None), ("-",10,None), ("-0",10,0),
            ("+1",None,None), ("+1",10,1), ("-_1",10,None), ("1_",10,None),
            ("1__0",10,None), ("1_0",10,10), ("0_1",None,None), ("0_1",10,1),
            ("0x",None,None), ("-0x80",None,-128), ("0X_1",None,None),
            ("0xF",16,None), ("0b2",None,None), ("0o77",None,63), ("z",36,35),
            ("2",2,None), ("1",1,None), ("1",37,None), ("１",10,None)]:
        check(parse(text,8,True,radix) == expected, (text,radix))
    # Sign, prefix, zero fill and padding in formatIntFast.
    for x,r,flag,width,precision in product((-128,0,127), (2,8,10,16), "#0+-", (0,4,12), (-1,4)):
        extra = int(x < 0 or flag == "+") + 2*int(r != 10 and flag == "#")
        digits = len(render(abs(x),r))
        count = max(digits, width-extra if flag == "0" and precision == -1 else precision)
        body = count+extra
        size = max(width,body)
        start = 0 if flag == "-" else size-body
        check(0 <= start <= start+extra+count-digits <= start+body <= size, "integer layout")
    print(f"[PASS] {checks} integer spellings, all 8-bit values, separators, prefixes, packed lanes and layout")


def parse_rune(text):
    if len(text) < 2 or text[0] != "'" or text[-1] != "'":
        return None
    if len(text) == 4 and text[1] == "\\":
        return dict(zip("nrtbfv0$\\'", "\n\r\t\b\f\v\0$\\'")).get(text[2])
    if len(text) == 3:
        return text[1]
    if text.startswith("'\\u{") and text.endswith("}'"):
        n = 0
        for ch in text[4:-2]:
            if ch not in "0123456789abcdefABCDEF":
                return None
            n = n*16+int(ch,16)
            if n > MASK:
                return None
        if n <= 0x10ffff and not 0xd800 <= n <= 0xdfff:
            return chr(n)
    return None


def literal_checks(ev):
    source = ev.files[PARSE].split("extend Bool <:")[1]
    for length, word in ((4,"true"), (5,"false")):
        clause = source.split(f"strData.size == {length}")[1].split("{")[0]
        indexes = re.findall(r"strData\[(\d)\] == b'(.)'",clause)
        check("".join(ch for i,ch in sorted(indexes)) == word, "Bool byte order")
        check(f'"{word}"' in ev.files["core/to_string.cj"], "Bool rendering")
        for sample in (word, word.upper(), word.title(), word+" ", word[:-1], "1", "0", ""):
            buf = sample.encode()
            matched = len(buf) == length and all(buf[int(i)] == ord(ch) for i,ch in indexes)
            check(matched == (sample == word), sample)
    for text, value in [("'a'","a"), ("'文'","文"), ("'\\n'","\n"), ("'\\z'",None),
                        ("''",None), ("abc",None), ("'ab'",None), ("'\\u{FG}'",None)]:
        check(parse_rune(text) == value, text)
    for n in (0, 0x7f, 0x800, 0xd7ff, 0xd800, 0xdfff, 0xe000, 0x10ffff, 0x110000, 1<<64):
        ch = parse_rune("'\\u{%x}'" % n)
        expected = chr(n) if n <= 0x10ffff and not 0xd800 <= n <= 0xdfff else None
        check(ch == expected, n)
        if ch is not None:
            for width, left in product((0,1,2,5), (True,False)):
                padding = max(0,width-1)
                buf = bytearray(b" "*(len(ch.encode())+padding))
                start = 0 if left else padding
                buf[start:start+len(ch.encode())] = ch.encode()
                check(buf.decode() == (ch.ljust(width) if left else ch.rjust(width)), n)
    if parse_rune("'\\u{}'") == "\0" and "return Option<UInt64>.Some(num)" in ev.files[BASE]:
        ev.report(BASE,"match (charsToInteger(",r"Rune '\u{}' has no hex digits but the empty fold returns U+0000.",
                  after="func unicodeToChar", requires=("data.size < 5",), unless=("data.size < 7",))
    print("[PASS] Bool spellings, Rune escapes, scalar boundaries and UTF-8 padding")


def fbits(x):
    return int.from_bytes(struct.pack(">d", x), "big")


def half(x):
    return struct.unpack(">e", struct.pack(">e", x))[0]


def from_float64(x):
    if -65504 <= x <= 65504:
        return half(x)
    return math.inf if x > 0 else -math.inf


def eisel_bits(m, q, hi, lo):
    """Normal Eisel-Lemire branch. None means the original spelling is retried."""
    lz = 64-m.bit_length()
    w = m << lz
    upper, lower = divmod(w*hi, 1<<64)
    if upper & 511 == 511:
        carry, lower = divmod(lower+((w*lo)>>64), 1<<64)
        upper += carry
        if lower == MASK and upper & 511 == 511:
            return None
    top = upper >> 63
    shift = 9+top
    mant54 = upper >> shift
    biased = ((217706*q)>>16)+1086+top-lz
    if biased < -54:
        return 0
    if biased > 2047:
        return 2047 << 52
    if biased <= 0 or biased == 2047 or (mant54 & 1 and not upper & ((1<<shift)-1)):
        return None
    mant53 = (mant54+1) >> 1
    if mant53 >= 1<<53:
        mant53 >>= 1
        biased += 1
    return (biased << 52) | (mant53 & ((1<<52)-1))


def float_checks(ev):
    tables = ev.files["convert/float_pow5_table.cj"]
    words = [int(x,16) for x in re.findall(r'0x([a-f0-9]+)u64',tables)]
    check(len(words) == 2*651, "pow5 table length")
    check(re.findall(r"1e(\d+)", tables.split("FLOAT_POW10_EXACT")[1].split("]")[0])
          == [str(i) for i in range(23)], "Clinger exact powers")
    accepted = 0
    for i,q in enumerate(range(-342,309)):
        a,b = 5**max(q,0),5**max(-q,0)
        exponent = a.bit_length()-1 if q >= 0 else -b.bit_length()
        shift = 127-exponent
        exact = (a << max(shift,0)) // (b << max(-shift,0))
        hi,lo = words[i],words[i+651]
        check(((hi<<64)|lo) == exact and (152170*q)>>16 == exponent, ("pow5",q))
        for m in (1, 3, 123456789, 2**53+1, 10**19-1):
            result = eisel_bits(m,q,hi,lo)
            if result is not None:
                check(result == fbits(float(f"{m}e{q}")), (m,q,result))
                accepted += 1

    # Decimal scanner: no separators, ASCII trim and at least one mantissa
    # digit. The long spelling fallback precedes the signed-zero branch.
    grammar = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?"
    for raw in ("-0.0", " +.25E+2 ", "1.", "1e-4", "18446744073709551616",
                "1e999", "-0e999", "1_2", "+.", ".e2", "1e+", "1.2.3", ""):
        text = raw.strip(" \t\n\r\v\f")
        valid = bool(re.fullmatch(grammar, text))
        if not valid:
            check(raw in ("1_2", "+.", ".e2", "1e+", "1.2.3", ""), raw)
            continue
        mant, _, power = text.lower().lstrip("+-").partition("e")
        whole, _, frac = mant.partition(".")
        digits = whole+frac
        m = int(digits) & MASK
        q = int(power or "0")-len(frac)
        if len(digits) > 19:
            check(m == 0 and float(text) != 0, "wrapped mantissa fallback")
        elif m == 0:
            check(fbits(float(text)) == (int(text.startswith("-")) << 63), raw)
        elif m < 2**53 and abs(q) <= 22:
            v = float(m)*10**q if q >= 0 else float(m)/10**-q
            check(v == abs(float(text)), raw)
        else:
            check(q > 308 and math.isinf(float(text)), raw)
    # Midpoints on the Float32 normal path must be reparsed from input.
    mid = 1+2**-24
    check([fbits(x) & 0x1fffffff == 0x10000000 for x in
           (math.nextafter(mid,0), mid, math.nextafter(mid,2))] == [False,True,False],
          "Float32 midpoint")
    # Exact rational oracle for formatFixedSmall, including both tie parities.
    for x,p in product((0.,-0.,5e-324,0.125,0.375,0.5,1.5,2.5,-3.5,9.999,1e12),range(5)):
        bits = fbits(x)
        shift = 1075 - ((bits>>52)&2047) - p
        scaled = ((bits & ((1<<52)-1)) | (1<<52))*5**p
        n,rest = divmod(scaled, 1<<shift)
        n += int(rest > 1<<(shift-1) or (rest == 1<<(shift-1) and n%2))
        check(n == round(Fraction(abs(x))*10**p), ("fixed",x,p))
    print(f"[PASS] 651 pow5 pairs, {accepted} Float64 fast conversions, Float32 midpoint and fixed rounding")

    body = "extend Float16 <: FloatParsable"
    if from_float64(float("NaN")) == -math.inf:
        ev.report(PARSE, "-Float16_INF", "Float16.parse('NaN') maps unordered comparisons to negative infinity.",
                  after=body, requires=("else if (n > 0.0)",), unless=("isNaN",))
    if math.isinf(from_float64(65505)) and half(65505) == 65504:
        ev.report(PARSE, "n <= Float64(MAXVAL_F16)",
                  "65505 overflows prematurely to +Inf under nearest-even binary16 semantics (expected 65504).",
                  after=body)
    text = "1.00048828125000001"
    midpoint = Fraction(1)+Fraction(1,2048)
    if Fraction(text) > midpoint == Fraction(float(text)) and from_float64(float(text)) == 1:
        ev.report(PARSE, "Float16.fromFloat64(value)",
                  f"{text} rounds twice to 1 via binary64, direct nearest binary16 is 1.0009765625.",
                  after="func parseFloat16(", requires=("parseFloat64Core(data)",))


def split_parameters(text):
    """utils.cj tokenization, with TypeInfo.get represented by its input."""
    text = text.strip()
    if not text:
        return []
    start = parens = angles = 0
    result = []
    for i, ch in enumerate(text[:-1]):
        if min(parens, angles) < 0:
            return None
        parens += (ch == "(") - (ch == ")")
        angles += (ch == "<") - (ch == ">")
        if not parens and not angles and ch == ",":
            value = text[start:i].strip()
            if not value:
                return None
            result.append(value)
            start = i+1
    return result+[text[start:].strip()]


def reflection_checks(ev):
    masks = dict((name,1<<int(bit)) for name,bit in re.findall(
        r"case (\w+) => 0x1 << (\d+)",ev.files["reflect/modifier_info.cj"]))
    order = "Open Override Redef Abstract Sealed Mut Static".split()
    check(list(masks) == order, "modifier order")
    for m in range(8192):
        flags = [key for key,bit in masks.items() if m & bit]
        check(flags == [key for i,key in enumerate(order,6) if (m >> i) % 2], m)
    # Discover by exact parameter names. Only apply checks actual subtyping.
    overloads = (("f",("Animal",)),("f",("Dog",)),("g",()),("init",("Dog",)))
    for name, types in product(("f","g","init","absent"), ((),("Dog",),("Animal",),("Dog","Dog"))):
        found = next((i for i,(n,p) in enumerate(overloads) if name == n and
                      len(p) == len(types) and all(a == b for a,b in zip(p,types))), None)
        check((found is not None) == ((name,types) in overloads), (name,types))
    # signatureTypes has return type at slot 0.
    for n in range(6):
        signature = ("R",)+tuple(range(n))
        check([signature[i+1] for i in range(len(signature)-1)] == list(range(n)), n)
    for text,expected in (("",[]), ("F<A,B>, C",["F<A,B>","C"]),
                          ("(A,B),C",["(A,B)","C"]), ("A,,B",None)):
        check(split_parameters(text) == expected, text)
    arrow = "(Int64)->Bool,Int64"
    if split_parameters(arrow) is None:
        ev.report(UTIL, "case '>' => angleBrackets--",
                  f"parseParameterTypes treats the arrow in {arrow} as a closing angle and rejects the list.",
                  after="func parseParameterTypes", requires=("angleBrackets < 0",), unless=("b'-'",))
    if split_parameters("Int64)") == ["Int64)"]:
        ev.report(UTIL, "for (index in 0..parameterTypes.size - 1)",
                  "parseParameterTypes skips the final ')' in Int64) and forwards an unbalanced name to TypeInfo.get.",
                  after="func parseParameterTypes", unless=("if (parentheses != 0 || angleBrackets != 0) {",))
    # hasTrailingGenericInput recognizes '->', but the recursive parser does not.
    name = "Array<(Int64)->Bool>"
    end = name.index(">")
    if name[6:end] == "(Int64)-":
        ev.report(TYPE, "else if (name[idx] == b'>')",
                  f"parseGenericString closes {name} at the arrow and extracts '(Int64)-'.",
                  after="func parseGenericString", requires=("name[start..idx]",), unless=("b'-'",))
    def super_interfaces(current, entries):
        supers = [x for x in entries if x != current]
        if "Any" not in supers:
            supers.append("Any")
        return supers

    for entries in ((), ("I","J","Any"), ("I","J")):
        supers = super_interfaces("I", entries)
        check("I" not in supers and supers.count("Any") == 1, "interface list")
    if "Any" in super_interfaces("Any", ()):
        ev.report(TYPE, "interfaceList.add(anyType)",
                  "superInterfaces filters self but appends Any back for Any, creating a self-edge.",
                  after="public prop superInterfaces:", requires=("pointer == _info","if (!hasAny)"))
    print("[PASS] 8192 modifier masks, overload lookup, signature indexing, parameter splitting")


def runtime_checks(files):
    # Derive forwarding targets from the actual wrappers, including deprecated aliases.
    gc = files["runtime/runtime_gc.cj"]
    for wrapper, target, arg in (("GC","gc","heavy: heavy"),("gc","invokeGC","heavy"),
                                 ("SetGCThreshold","setGCThreshold","value"),
                                 ("setGCThreshold","setCjGCThreshold","value")):
        body = gc.split("\npublic func "+wrapper+"(")[1].split("\n}")[0]
        check(target+"("+arg+")" in body, wrapper)
    memory = files["runtime/runtime_memoryInfo.cj"]
    cap = int(re.search(r"MAX_PATH_LENGTH: Int64 = (\d+)",memory)[1])
    for text,valid in [("",False), ("a",True), ("a\0",False), ("x"*4096,True),
                       ("x"*4097,False), ("文"*1366,False)]:
        check((0 < len(text.encode()) <= cap and "\0" not in text) == valid, "path")
    for bits in (32,64):
        for raw in (0,1,2**(bits-1),2**bits-3,2**bits-2,2**bits-1):
            ret = raw if raw < 1<<63 else raw-(1<<64)
            status = "bytes" if ret >= 0 else {-1:"open",-2:"value"}.get(ret,"unknown")
            check((status == "bytes") == (raw < 1<<63), (bits,raw))
    # Platform-specific counts are inputs, including Linux sysconf failure.
    for primary,fallback in product((-1,0,1,4),repeat=2):
        apple = primary if primary >= 1 else fallback if fallback >= 1 else 1
        check(apple >= 1 and (primary < 1 or apple == primary), "Apple CPU fallback")
    proc = files["runtime/runtime_processorInfo.cj"]
    for name in ("startCPUProfiling","stopCPUProfiling"):
        for body in proc.split("\npublic func "+name+"(")[1:]:
            check("if (!success) { throw ProfilingInfoException" in " ".join(body.split("\n}")[0].split()),name)
    print("[PASS] GC forwarding, processor fallback/profiling, memory result codes and path boundaries")


def heap_sort(keys):
    heap = []
    for key in keys:
        i = len(heap)
        heap.append(key)
        while i:
            parent = (i-1)//4
            if heap[i] >= heap[parent]:
                break
            heap[i],heap[parent] = heap[parent],heap[i]
            i = parent
    while heap:
        yield heap[0]
        heap[0] = heap[-1]
        heap.pop()
        i = 0
        while 4*i+1 < len(heap):
            first = 4*i+1
            child = min(range(first,min(first+4,len(heap))),key=heap.__getitem__)
            if heap[child] >= heap[i]:
                break
            heap[child],heap[i] = heap[i],heap[child]
            i = child


def skip(previous, interval, now):
    tick = previous+interval
    if tick >= now:
        return tick, tick-now
    while tick < now:
        tick += interval
    return tick-interval, 0


def timer_checks(ev):
    for keys in product(range(3),repeat=8):
        check(list(heap_sort(keys)) == sorted(keys), keys)
    for duration in range(-3,5):
        delay = duration if duration > 0 else 0
        for now in range(10):
            check(now + delay == max(now, now + duration), "after/reload")
    for now,interval in product(range(16),range(1,6)):
        tick,delay = skip(0,interval,now)
        check((tick,delay) == (interval,interval-now) if interval >= now else
              (tick < now <= tick+interval and tick % interval == 0 and delay == 0), "Skip")
        burst = max(0,interval-now)
        check(now+burst == max(now,interval), "Burst")
    prev,first = skip(0,10,30)
    _,second = skip(prev,10,30+first)
    if first == second == 0:
        ev.report(TIMER,"previousTick.value = scheduledTick - interval",
                  "Skip with last=0, interval=10 and two clock samples at 30 requests two immediate catch-ups.",
                  after="func skipStyleTick", requires=("while (scheduledTick < currentTime)",))
    # The checked time and the subsequent reload use different clock reads.
    sampled,delay,final,reloaded = 8,2,10,9
    if sampled+delay <= final < reloaded+delay and "endTime = MonoTime.now() + realDelay" in ev.files[TIMER]:
        ev.report(TIMER,"now + interval",
                  "repeatDuring admits 8+2 at cutoff 10, then reload at 9 sets endTime=11 past the cutoff.",
                  after="func tickDuring", requires=("nextTickTime > finalTime","return interval"))
    # Reduced finite MonoTime range. Halving is not saturation.
    def deadline(now, delay, limit):
        return now + (delay if now+delay <= limit else delay//2)

    limit, now, requested = 100, 10, 100
    if deadline(now, requested, limit) < min(limit, now+requested):
        for method in ("init(delay: Duration", "func reload(duration:"):
            ev.report(TIMER,"MonoTime.now() + realDelay / 2",
                      f"{method.split('(')[0].split()[-1]} halves an overflowing delay, allowing an early deadline "
                      "(scaled maximum 100, now 10, delay 100 gives 60).", after=method)
    def scheduler_magnitude(identifier):
        return 0-identifier if identifier < 0 else identifier

    ids = [-(1<<63), -65, -1, 0, 1, 65, (1<<63)-1]
    overflow = [x for x in ids if scheduler_magnitude(x) >= 1<<63]
    if overflow == [-(1<<63)]:
        ev.report(TIMER,"(0 - id) % SCHEDULER_COUNT",
                  "getScheduler negates Int64.Min before taking modulo 64, exceeding Int64.Max at ID wrap.",
                  after="func getScheduler(")
    # Eleven enqueues and cancels after consume(), before the cleanup test.
    # The reset covers the entire counter, the cleanup pass only covers heap.
    heap = [True]  # live timer already considered by schedule()
    queue = [False]*11
    counter = queue.count(False)
    if counter > 10 and counter > len(heap)//4:
        counter = 0
        heap = [enabled for enabled in heap if enabled]
    heap.extend(queue)
    for enabled in heap:
        if not enabled:
            counter -= 1
    if counter < 0 and "cancelCount.fetchSub(1)" in ev.files[TIMER]:
        ev.report(TIMER,"cancelCount.store(0)",
                  f"cleaning only the heap drops credits for 11 cancelled queued timers, later polls leave cancelCount={counter}.",
                  after="func clearCancelledTimers()", requires=("let source = heap",), unless=("queue.remove()",))
    print("[PASS] 6561 four-way heap traces, Delay/Skip/Burst and cutoff boundary checks")


def run(files):
    ev = Evidence(files)
    integer_checks(files)
    literal_checks(ev)
    float_checks(ev)
    reflection_checks(ev)
    runtime_checks(files)
    timer_checks(ev)
    return ev.count
