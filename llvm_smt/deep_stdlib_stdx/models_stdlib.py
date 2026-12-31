"""std.* models. Each builder returns constraints whose satisfiability is a VIOLATION of the property.
b = normalized production body, f = normalized whole file (for same-file helpers)."""
from z3 import (And, BitVec, BitVecVal, BitVecs, Bool, Bools, Extract, If, Int, Ints, LShR, Not, Or,
                ULE, ULT, UGT, ZeroExt)
from vc import E, grab, table

MODELS = {}
R = "stdlib/libs/std/"
BIG = 1 << 40
HIGH = 0x8080808080808080
ONES = 0x0101010101010101


def model(mid, file, line, old, new, vc, mutant):
    def reg(fn):
        MODELS[mid] = dict(repo="cangjie-runtime", file=R + file, line=line, old=old, new=new, vc=vc, mutant=mutant, fn=fn)
        return fn
    return reg


def rng(*vs, lo=0, hi=BIG):
    return And(*[And(v >= lo, v <= hi) for v in vs])


@model("std_fs_readlink", "fs/native/file_system_win.c", 1655, "+ (size_t)nameLengthBytes >", ">",
       "accepted reparse print-name lies inside returned bytes, even and non-empty", "drop nameLength from the extent check")
def _(b, f):
    g = grab(b, r"if \((dwBytesReturned < bufferHeaderSize \|\| .*?nameLengthBytes == 0)\) \{").replace("sizeof(WCHAR)", "2")
    ret, o, n = BitVec("ret", 32), BitVec("off", 16), BitVec("len", 16)
    ret, o, n = ZeroExt(32, ret), ZeroExt(48, o), ZeroExt(48, n)
    h = BitVecVal(20, 64)
    rej = E(g, {"__c__": 1, "dwBytesReturned": ret, "bufferHeaderSize": h, "nameOffsetBytes": o, "nameLengthBytes": n}, True)
    return [Not(rej), Or(UGT(h + o + n, ret), n == 0, (o | n) & 1 != 0)]


@model("std_core_split_spill", "core/string_common.cj", 741, "spillIdx >= heapBuf.size", "spillIdx > heapBuf.size",
       "spill index is in bounds after geometric growth", "growth guard >= becomes >")
def _(b, f):
    total, cap = BitVecs("total cap", 64)
    env = {"total": total, "heapBuf.size": cap}
    env["spillIdx"] = E(grab(b, r"let spillIdx = (total - 32) if"), env)
    grow = E(grab(b, r"if \((spillIdx >=? heapBuf.size)\)"), env)
    nxt = E(grab(b, r"let nextCap = (if .*?<< 1 \})"), env)
    s = env["spillIdx"]
    return [rng(total, cap), Or(cap == 0, cap >= 64), Not(E(grab(b, r"if \((total < 32)\) \{ stackBuf"), env)), s <= cap,
            Not(And(s >= 0, s < If(grow, nxt, cap)))]


def group_step(b, f, var, step, mask, words_rx):
    grab(f, words_rx)
    w, g, s = BitVecs("words group step", 64)
    env = {var: g, step: s, mask: w - 2}
    inc = int(grab(b, re_escape(step) + r" \+= (\d+)"))
    n = E(grab(b, r"[^r] " + var + r" = (\(" + var + r" \+ " + step + r"\)(?: & (?:\(" + mask + r" \+ 1\)|" + mask + r"))?) \}"), env)
    return [rng(w, lo=2), w & (w - 1) == 0, rng(g, s), g & 1 == 0, g + 1 < w, s % 2 == 0, s >= inc,
            Not(And(n >= 0, n & 1 == 0, n + 1 < w))]


def re_escape(s):
    return s.replace(".", r"\.")


@model("std_collection_hashset_probe", "collection/hash_set.cj", 1015, "(group + step) & mask", "(group + step)",
       "probe keeps group even with group and group+1 inside ctrl", "probe wraparound mask removed")
def _(b, f):
    return group_step(b, f, "group", "step", "mask", r"groupMask = (words - 2)")


@model("std_collection_hashmap_remove", "collection/hash_map.cj", 3164, "(g2 + step2) & g2Mask", "(g2 + step2)",
       "remove probe keeps both ctrl words in bounds", "probe wraparound mask removed")
def _(b, f):
    return group_step(b, f, "g2", "step2", "g2Mask", r"g2Mask = if \(cap == HASHMAP_MIN_CAPACITY\) \{ 0 \} else \{ (nw - 2) \}")


@model("std_collection_hashmap_contains", "collection/hash_map.cj", 3614, "& 63u64)) & g2Mask", "& 63u64))",
       "home group of any 64-bit hash is even and in bounds", "home-group mask removed")
def _(b, f):
    w, h, sh = BitVecs("words h shift", 64)
    n = E(grab(b, r"var g2 = (Int64\(.*?63u64\)\)(?: & g2Mask)?) var"), {"h": h, "slotsArr.g2Shift": sh, "g2Mask": w - 2})
    return [rng(w, lo=2), w & (w - 1) == 0, Not(And(n >= 0, n & 1 == 0, n + 1 < w))]


def helper(f, name):
    return grab(f, r"func " + name + r"\([^)]*\): \w+ \{ (?:let x = word \^ splat )?return (.*?) \}")


@model("std_collection_hashmap_replace", "collection/hash_map.cj", 2877, "h2Tag(h) * SWAR_ONES", "h2Tag(h) + SWAR_ONES",
       "no false negative: a lane holding H2(h) is always flagged", "splat * becomes +")
def _(b, f):
    h, word = BitVecs("h word", 64)
    tag = lambda x: E(helper(f, "h2Tag"), {"h": x})
    env = {"h": h, "h2Tag": tag, "SWAR_ONES": BitVecVal(ONES, 64), "SWAR_HIGH": BitVecVal(HIGH, 64)}
    splat = E(grab(b, r"let splat = (h2Tag\(h\) . SWAR_ONES)"), env)
    m = E(helper(f, "swarMatchH2"), dict(env, x=word ^ splat))
    t = Extract(7, 0, tag(h))
    return [Or(*[And(Extract(8 * i + 7, 8 * i, word) == t, Extract(8 * i + 7, 8 * i + 7, m) == 0) for i in range(8)])]


@model("std_collection_hashmap_get_refl", "collection/hash_map.cj", 1305, "m &= m - 1u64", "m &= m - 0u64",
       "min-capacity scan visits lane < 8 and clears exactly that lane", "clear-lowest m-1 becomes m-0 (lane never cleared)")
def _(b, f):
    m = BitVec("m", 64)
    lane = E(helper(f, "swarFirstLane"), {"mask": m, "SWAR_LANE_MUL": BitVecVal(0x0001020304050607, 64)})
    grab(f, r"const SWAR_LANE_MUL: UInt64 = (0x0001_0203_0405_0607)u64")
    n = m & E(grab(b, r"let s = swarFirstLane\(m\) m &= (m - \du64)"), {"m": m})
    bit = BitVecVal(0x80, 64) << (lane * 8)
    return [m != 0, m & ~BitVecVal(HIGH, 64) == 0, Not(And(lane >= 0, lane < 8, m & bit != 0, n == m & ~bit))]


@model("std_collection_hashmap_get_local", "collection/hash_map.cj", 1377, "let base1 = base0 + 8", "let base1 = base0 + 4",
       "base|lane equals base+lane and addresses a slot below capacity", "second group base off by four")
def _(b, f):
    w, g, l = BitVecs("words g2 lane", 64)
    env = {"g2": g}
    env["base0"] = E(grab(b, r"let base0 = (g2 << \d) while"), env)
    env["base1"] = E(grab(b, r"let base1 = (base0 \+ \d) while"), env)
    env["swarFirstLane"] = lambda _m: l
    env["m0"] = env["m1"] = l
    s0 = E(grab(b, r"let s = (base0 \| swarFirstLane\(m0\)) m0"), env)
    s1 = E(grab(b, r"let s = (base1 \| swarFirstLane\(m1\)) m1"), env)
    return [rng(w, lo=2), rng(g), g & 1 == 0, g + 1 < w, rng(l, hi=7),
            Not(And(s0 == 8 * g + l, s1 == 8 * (g + 1) + l, s1 < 8 * w))]


@model("std_net_wasip3_readtcp", "net/native/net_wasip3.c", 479, "(int)(result >> 4)", "(int)(result >> 3)",
       "status word decodes losslessly to a non-negative count", "count shift 4 becomes 3")
def _(b, f):
    r = BitVec("result", 32)
    c = E(grab(b, r"int count = \(int\)\((result >> \d)\)"), {"result": r}, True)
    st = E(grab(b, r"if \(\((result & 0xf)\) == DROPPED"), {"result": r})
    return [r != 0xFFFFFFFF, Not(And(c >= 0, (c << 4) | st == r))]


@model("std_net_wasip3_writetcp", "net/native/net_wasip3.c", 511, ": ENOTCONN)", ": 0)",
       "a missing transmit stream always reports a non-zero errno", "ENOTCONN fallback becomes 0")
def _(b, f):
    err, shut = Int("tx_error"), Bool("tx_shut")
    x = E(grab(b, r"if \(!s->tx.end\) \{ return fail\((.*?)\); \}"),
          {"__c__": 1, "s->tx.error": err, "s->tx.shut": shut, "EPIPE": 32, "ENOTCONN": 107})
    return [err >= 0, x == 0]


@model("std_net_wasip3_create", "net/native/net_wasip3.c", 593, "type == CJ_DGRAM && ", "",
       "accepted tcp/udp request has matching socket type and protocol", "udp socket-type conjunct removed")
def _(b, f):
    import re
    ty, pr = Ints("type protocol")
    ct, cu = Ints("cmp_tcp cmp_udp")
    env = {"__c__": 1, "net": Bool("net"), "type": ty, "protocol": pr, "cmp_tcp": ct, "cmp_udp": cu, "CJ_STREAM": 1,
           "CJ_DGRAM": 2, "IPPROTO_TCP": 6, "IPPROTO_UDP": 17}
    g = lambda n: E(re.sub(r'strcmp\(net, "(\w+)"\)', r"cmp_\1", grab(b, r"bool " + n + r" = (.*?);")), env)
    env["tcp"], env["udp"] = g("tcp"), g("udp")
    rej = E(grab(b, r"if \((!tcp && !udp)\)"), env)
    ok = Or(And(ct == 0, ty == 1, Or(pr == 0, pr == 6)), And(cu == 0, ty == 2, Or(pr == 0, pr == 17)))
    return [Not(rej), Not(And(ct == 0, cu == 0)), Not(ok)]


@model("std_net_wasip3_connect", "net/native/net_wasip3.c", 679, "if (s->tx.busy)", "if (s->tx.end)",
       "tcpConnect is reached only on an idle unconnected TCP socket", "busy guard tests the wrong field")
def _(b, f):
    env = {"__c__": 1, "s": Bool("s"), "s->tcp": Bool("tcp"), "s->tx.busy": Bool("busy"), "s->tx.end": Bool("end")}
    pre = b[: b.index("tcpConnect(&args")]
    rej = [E(grab(pre, r"if \((" + rx + r")\) \{ return fail\(EALREADY\)"), env) for rx in (r"s->tx\.(?:busy|end)",)]
    second = grab(pre, r"fail\(EALREADY\); \} if \((.*?)\) \{ return fail\(EISCONN\)")
    udp = E(grab(pre, r"if \((!s->tcp)\) \{ setAddr"), env)
    null = E(grab(pre, r"if \((!s) \|\|"), env)
    return [Not(null), Not(udp), Not(rej[0]), Not(E(second, env)), Not(And(env["s"], env["s->tcp"], Not(env["s->tx.busy"]), Not(env["s->tx.end"])))]


@model("std_net_wasip3_waitrecv", "net/native/net_wasip3.c", 771, "malloc(READ_AHEAD)", "malloc(READ_AHEAD / 2)",
       "read-ahead transfer never exceeds its allocation", "allocation halved")
def _(b, f):
    n = BitVec("count", 64)
    env = {"READ_AHEAD": BitVecVal(int(grab(f, r"READ_AHEAD = (\d+)")), 64)}
    size, ask = E(grab(b, r"malloc\((.*?)\)"), env, True), E(grab(b, r"readTcp\(s, s->ahead, (.*?), end\)"), env)
    return [n >= 0, n <= ask, E(grab(b, r"if \((count > 0)\)"), {"count": n}), n > size]


@model("std_net_wasip3_receive", "net/native/net_wasip3.c", 900, "len < s->aheadLen", "len > s->aheadLen",
       "buffered copy fits both the caller buffer and the read-ahead data", "min() comparison inverted")
def _(b, f):
    n, a, o = BitVecs("len aheadLen aheadOffset", 32)
    c = E(grab(b, r"uint32_t count = (len . s->aheadLen.*?);"), {"len": n, "s->aheadLen": a, "s->aheadOffset": o}, True)
    return [ULE(o, a), ULE(a, 16384), Not(And(ULE(c, n), ULE(c, a - o)))]


@model("std_time_zonerule_parse", "time/timezone.cj", 58, "week > 5", "week > 6",
       "accepted Mm.w.d rule has month 1..12, week 1..5, weekday 0..6", "week upper bound 5 becomes 6")
def _(b, f):
    mon, week, day, n, c = Ints("mon week day rest_size rest0")
    env = {"mon": mon, "week": week, "day": day, "rest.size": n, "rest[0]": c}
    gs = [E(grab(b, r"if \((" + v + r" < \d \|\| .*?)\) \{ throw"), env) for v in ("mon", "week")]
    gd = E(grab(b, r"if \((day < 0 \|\| day > 6)\)"), env)
    return [n >= 0, *[Not(g) for g in gs], Not(gd),
            Not(And(mon >= 1, mon <= 12, week >= 1, week <= 5, day >= 0, day <= 6, n > 0, c == 46))]


@model("std_time_parse_tzoffset", "time/timezone.cj", 706, "mins > 59", "mins > 599",
       "|offset| <= 24:59:59, so the later Int32 narrowing is exact", "minute bound 59 becomes 599")
def _(b, f):
    h, m, s = Ints("hours mins secs")
    env = {"hours": h, "mins": m, "secs": s, "SECS_PER_HOUR": 3600, "SECS_PER_MINUTE": 60}
    rej = [E(grab(b, r"if \((" + v + r" < 0 \|\| " + v + r" > \d+)\)"), env) for v in ("hours", "mins", "secs")]
    off = E(grab(b, r"var off = (.*?) if"), env) + E(grab(b, r"off \+= (mins.*?) if"), env) + E(grab(b, r"off \+= (secs) if"), env)
    neg = Bool("neg")
    r = If(neg, -off, off)
    return [*[Not(x) for x in rej], Not(And(r >= -89999, r <= 89999))]


@model("std_time_load_tzdata", "time/timezone.cj", 331, ">= tzifLocalTimes.size", "> tzifLocalTimes.size",
       "every transition type index is below localTimes.size", ">= becomes >")
def _(b, f):
    mx, ix = BitVecs("maxIndex index", 8)
    n = BitVec("size", 64)
    up = E(grab(b, r"if \((tzifTransTimes\[i\]\.index > maxIndex)\)"), {"tzifTransTimes[i].index": ix, "maxIndex": mx}, True)
    after = If(up, ix, mx)
    rej = E(grab(b, r"if \((Int64\(maxIndex\) >=? tzifLocalTimes\.size)\)"), {"maxIndex": ZeroExt(56, after), "tzifLocalTimes.size": n})
    return [rng(n), Not(rej), ZeroExt(56, ix) >= n]


@model("std_core_ascii_lower", "core/string.cj", 1591, "c <= ASCII_Z) { c ^ 0x20 }", "c < ASCII_Z) { c ^ 0x20 }",
       "scalar case fold equals ASCII lower for all 256 bytes", "upper bound <= becomes <")
def _(b, f):
    c = BitVec("c", 8)
    r = E(grab(b, r"arraySetUnchecked\(out, i, (if .*?\} else \{ c \})\)"), {"c": c, "ASCII_A": 65, "ASCII_Z": 90}, True)
    return [r != If(And(ULE(65, c), ULE(c, 90)), c + 32, c)]


@model("std_core_ascii_upper", "core/string.cj", 1691, "swarWrite8(out, size - 8, tail", "swarWrite8(out, size - 9, tail",
       "overlapping SWAR tail stays in bounds and covers every remaining byte", "tail origin shifted by one")
def _(b, f):
    i, n = BitVecs("i size", 64)
    env = {"i": i, "size": n}
    more = E(grab(b, r"while \((i \+ 8 <= size)\) \{ let next"), env)
    rem = E(grab(b, r"if \((i < size)\) \{ let tail"), env)
    t = E(grab(b, r"swarWrite8\(out, (size - \d), tail"), env)
    return [rng(i, n), i >= 8, i % 8 == 0, Not(more), rem, Not(And(t >= 0, t <= i, t + 8 == n))]


@model("std_core_scan_byte", "core/string.cj", 3790, "pos > base)", "pos >= base)",
       "overlapping 32-byte tail never starts before base", "strict progress guard relaxed")
def _(b, f):
    p, a, e = BitVecs("pos base end", 64)
    env = {"pos": p, "base": a, "end": e, "VECTOR_OFFSET_32": int(grab(f, r"const VECTOR_OFFSET_32: Int64 = (\d+)"))}
    g = E(grab(b, r"if \((pos < end && pos >=? base)\)"), env)
    t = E(grab(b, r"let tail = (end - VECTOR_OFFSET_32)"), env)
    # The tail block is reached only after the 32-byte loop exits, so its negated condition holds.
    done = Not(E(grab(b, r"while \((pos \+ VECTOR_OFFSET_32 <= end)\)"), env))
    return [rng(p, a, e), Or(p == a, p >= a + 32), done, g, Not(And(t >= a, t + 32 <= e, t <= p + 32))]


@model("std_core_index_of_substr", "core/string.cj", 4330, "startIndex > orgLen - patLen", "startIndex > orgLen",
       "candidate window and all probe offsets lie inside haystack and needle", "start bound ignores needle length")
def _(b, f):
    p, n, s, o = Ints("patLen orgLen startIndex orgBase")
    env = {"patLen": p, "orgLen": n, "startIndex": s, "orgBase": o}
    rej = E(grab(b, r"if \((patLen <= 0 \|\| .*?)\) \{ return -1"), env)
    o1, o2 = E(grab(b, r"var off1 = (patLen / 3)"), env), E(grab(b, r"var off2 = (\(patLen \* 2\) / 3)"), env)
    o3 = E(grab(b, r"let off3 = (patLen - 1)"), env)
    last, org = E(grab(b, r"let last = (.*?) let"), env), E(grab(b, r"let origin = (.*?) var"), env)
    return [o >= 0, n >= 0, Not(rej), Not(And(0 <= o1, o1 <= o2, o2 <= o3, o3 < p, org >= o, org <= last, last + o3 < o + n))]


MONTHS = "January February March April May June July August September October November December".split()


@model("std_time_month_of", "time/i_enums.cj", 134, "case 2 => February", "case 2 => March",
       "Month.of maps 1..12 to calendar order", "February arm returns March")
def _(b, f):
    import re
    m = Int("mon")
    t = table([(int(k), MONTHS.index(v) + 1) for k, v in re.findall(r"case (\d+) => (\w+)", b)], m)
    return [m >= -5, m <= 20, t != If(And(m >= 1, m <= 12), m, -1)]


@model("std_time_month_to_integer", "time/i_enums.cj", 164, "case November => 11", "case November => 12",
       "Month.toInteger inverts Month.of", "November arm returns 12")
def _(b, f):
    import re
    m = Int("mon")
    t = table([(MONTHS.index(k) + 1, int(v)) for k, v in re.findall(r"case (\w+) => (\d+)", b)], m)
    return [m >= 1, m <= 12, t != m]


def remove_range(b):
    st, en, n = BitVecs("start end mySize", 64)
    cl = Bool("closed")
    env = {"start": st, "end": en, "mySize": n, "this.mySize": n, "closed": cl}
    rej = E(grab(b, r"if \((start < 0 \|\| .*?)\) \{ throw"), env)
    grab(b, r"if \(closed\) \{ (end\+\+) \}")
    env["end"] = e2 = If(cl, en + 1, en)
    empty = E(grab(b, r"if \((start >= end)\)"), env)
    mv = E(grab(b, r"let moveLen = (.*?) let"), env)
    env["removeLen"] = E(grab(b, r"let removeLen = (.*?) if"), env)
    ns = E(grab(b, r"let newSize = (.*?) let"), env)
    return [rng(n), Not(rej), Not(empty), Not(And(mv >= 0, e2 + mv == n, st + mv == ns, ns >= 0, ns < n))]


@model("std_collection_arraylist_remove", "collection/array_list.cj", 827, "closed && end == mySize", "closed && end > mySize",
       "range removal copies inside storage and yields 0 <= newSize < mySize", "closed-range end check weakened")
def _(b, f):
    return remove_range(b)


@model("std_collection_arraylist_remove_local", "collection/array_list.cj", 862, "end > mySize ||", "end > mySize + 1 ||",
       "local overload has the same copy and size invariant", "end bound off by one")
def _(b, f):
    return remove_range(b)


@model("std_core_simd_strstrn", "core/native/string_SIMD.c", 253, "i <= search_limit", "i <= search_limit + 1",
       "first/last probes and the sl-2 byte MemCmpN window stay inside the haystack", "loop bound off by one")
def _(b, f):
    ol, sl, i = BitVecs("ol sl i", 64)
    env = {"__c__": 1, "ol": ol, "sl": sl, "i": i}
    env["search_limit"] = E(grab(b, r"search_limit = (.*?);"), env)
    grab(f, r"memcmp\(a, b, \(size_t\)\((l - FIRST_AND_LAST)\)\)")
    last = E(grab(b, r"org\[(i \+ sl - 1)\]"), env)
    return [rng(ol, sl, i), sl >= 2, Not(E(grab(b, r"if \((sl > ol)\)"), env)), E(grab(b, r"; (i <= .*?); \+\+i"), env),
            Not(And(last >= 0, last < ol, i + 1 + (sl - 2) <= ol))]


@model("std_core_count_of_byte", "core/string.cj", 4489, "blocks == 7", "blocks == 8",
       "SWAR counters are flushed before the 8-bit horizontal sum can overflow", "flush threshold 7 becomes 8")
def _(b, f):
    import re
    vec, scalar = b.split("else if (length >= 8)")
    adds = len(re.findall(r"acc \+= swarZeroByteFlags", vec))
    bound = [adds * int(grab(vec, r"blocks == (\d+)")), int(grab(scalar, r"words == (\d+)"))]
    c = Ints(" ".join(f"lane{i}" for i in range(8)))
    s, which = sum(c), Bool("vector_path")
    lim = If(which, bound[0], bound[1])
    return [*[And(x >= 0, x <= lim) for x in c], s % 256 != s]


@model("std_fs_fix_long_path", "fs/utils.cj", 672, "path.size < 259", "path.size < 262",
       "a path returned without the extended prefix fits MAX_PATH with its NUL", "threshold 259 becomes 262")
def _(b, f):
    n = Int("size")
    return [n >= 0, E(grab(b, r"if \((path\.size < \d+)\) \{ return path"), {"path.size": n}), n + 1 > 260]


@model("std_net_sockaddr_init", "net/socket_ffi_sockaddr.cj", 85, "boundedSocketSize(3 + rawBytes.size, Int64(socket_address_un_len))",
       "3 + rawBytes.size", "sockaddr_un length never exceeds its 110-byte storage", "sun_path length clamp removed")
def _(b, f):
    n, ab = Int("rawSize"), Bool("abstract")
    x = E(grab(b, r"let addrLen: UInt32 = (if .*?\}) len = addrLen"),
          {"un._isAbstract": ab, "rawBytes.size": n, "socket_address_un_len": 110, "boundedSocketSize": lambda a, l: If(a < l, a, l)})
    # Both UnixSocketAddress constructors reject paths longer than MAX_UDS_PATH_LENGTH = 108.
    return [n >= 0, n <= 108, Not(And(x >= 2, x <= 110))]


@model("std_sync_timer_block_pop", "sync/timer.cj", 731, "index == currentCommitted", "index > currentCommitted",
       "a slot is claimed only if it is already committed and inside the block", "empty test == becomes >")
def _(b, f):
    i, c, a, n = Ints("index committed allocated SIZE")
    env = {"index": i, "currentCommitted": c, "allocated.load()": a, "TIMER_BLOCK_BUFFER_SIZE": n}
    done = E(grab(b, r"if \((index >= TIMER_BLOCK_BUFFER_SIZE)\)"), env)
    busy = And(E(grab(b, r"if \((currentCommitted != TIMER_BLOCK_BUFFER_SIZE)\)"), env),
               E(grab(b, r"if \((currentCommitted != allocated\.load\(\))\)"), env))
    none = E(grab(b, r"if \((index =?[=>] currentCommitted)\)"), env)
    # reserved is read before committed; both are monotone and reserved <= committed <= SIZE.
    return [n > 0, i >= 0, i <= c, c <= n, Not(done), Not(busy), Not(none), Not(And(i < c, i < n))]


@model("std_io_scan_bytes", "io/string_reader.cj", 280, "(cr - ones) & !cr", "(cr - ones) & cr",
       "SWAR filter never skips a target, CR or non-ASCII byte", "zero-byte test loses its complement")
def _(b, f):
    w = BitVec("word", 64)
    t, line = BitVec("target", 8), Bool("line")
    env = {"word": w, "target": ZeroExt(56, t), "line": line, "ones": BitVecVal(ONES, 64)}
    for v, rx in (("mask", r"let mask = (.*?) var"), ("x", r"let x = (.*?) let"), ("cr", r"let cr = (.*?) let"),
                  ("other", r"let other = (if .*?\} else \{ word \})")):
        env[v] = E(grab(b, rx), env)
    hit = E(grab(b, r"if \((\(\(\(\(x - ones\).*?!= 0u64)\) \{ break"), env)
    byte = [Extract(8 * k + 7, 8 * k, w) for k in range(8)]
    return [Not(hit), Or(*[Or(c == t, And(line, c == 13), And(Not(line), UGT(c, 127))) for c in byte])]
