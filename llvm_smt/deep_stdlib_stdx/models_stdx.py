"""stdx.* models. A satisfiable constraint list is a VIOLATION of the stated property."""
import re
from z3 import (And, BitVec, BitVecVal, BitVecs, Bool, Bools, Extract, If, Int, Ints, Not, Or, UGE, UGT, ULE, ULT)
from vc import E, grab, table

MODELS = {}
R = "src/stdx/"


def model(mid, file, line, old, new, vc, mutant):
    def reg(fn):
        MODELS[mid] = dict(repo="cangjie-stdx", file=R + file, line=line, old=old, new=new, vc=vc, mutant=mutant, fn=fn)
        return fn
    return reg


def zmin(a, b):
    return If(a < b, a, b)


@model("stdx_json_tape_scan", "encoding/json/native/json_tape.c", 387, "tape->length + 2 >", "tape->length + 1 >",
       "two appends per iteration fit after growth and depth stays below frames[]", "capacity guard counts one node")
def _(b, f):
    n, c, d = BitVecs("length capacity depth", 64)
    env = {"tape->length": n, "tape->capacity": c, "tape->depth": d, "TAPE_MAX_DEPTH": int(grab(f, r"#define TAPE_MAX_DEPTH (\d+)"))}
    grow, cap = E(grab(b, r"if \((tape->length \+ \d > tape->capacity)\)"), env), E(grab(b, r"int64_t capacity = (.*?);"), env)
    deep = E(grab(b, r"if \((tape->depth >= TAPE_MAX_DEPTH)\) \{ return -1"), env)
    frames = E(grab(f, r"TapeFrame frames\[(.*?)\]"), env)
    grab(f, r"tape->capacity = (size / 8 \+ 16);")
    return [n >= 0, n <= c, c >= 16, c < 1 << 40, d >= 0, d <= 100, Not(And(n + 2 <= If(grow, cap, c), Or(deep, d + 1 < frames)))]


@model("stdx_json_scan_number", "encoding/json/native/json_tape.c", 219, "(negative ? 1 : 0)", "1",
       "accepted integer payload has the parsed sign; pow10 index is in 0..22", "limit widened for non-negative values")
def _(b, f):
    m, x = BitVecs("mantissa exponent", 64)
    neg, dg = Bool("negative"), Int("digits")
    env = {"__c__": 1, "mantissa": m, "negative": neg, "INT64_MAX": BitVecVal(2**63 - 1, 64), "exponent": x}
    env["limit"] = E(grab(b, r"const uint64_t limit = (.*?);"), env, True)
    rej = E(grab(b, r"digits > 19 \|\| (mantissa > limit)\)"), env, True)
    pay = E(grab(b, r"node->payload = (negative .*?);"), env)
    fast = E(grab(b, r"&& (exponent >= -22 && exponent <= 22)\)"), env)
    idx = If(x < 0, -x, x)
    return [Or(And(Not(rej), If(neg, pay > 0, pay < 0)), And(fast, Not(And(idx >= 0, idx <= 22))))]


@model("stdx_http_scan_head", "net/http/buffered_conn.cj", 830, "let end = limit - 3", "let end = limit - 2",
       "CRLFCRLF window reads stay below curWrite", "scan end off by one")
def _(b, f):
    i, s, l = BitVecs("i start limit", 64)
    env = {"i": i, "start": s, "limit": l}
    env["end"] = E(grab(b, r"let end = (limit - \d) while"), env)
    off = max(map(int, re.findall(r"buf\[i \+ (\d)\]", b)))
    skip = E(grab(b, r"if \((start \+ 2 <= limit) && buf"), env)
    return [s >= 0, l >= s, l < 1 << 40, i >= s, Or(And(E("i < end", env), i + off >= l), And(skip, s + 1 >= l))]


@model("stdx_http2_client_readbody", "net/http/stream_client.cj", 1275, "f.size > copyLen", "f.size > copyLen + 1",
       "DATA payload is conserved: copied + retained == frame size", "a one-byte remainder is dropped")
def _(b, f):
    n, s = BitVecs("bufSize frameSize", 64)
    env = {"buf.size": n, "f.size": s, "min": zmin}
    env["copyLen"] = c = E(grab(b, r"let copyLen = (min\(.*?\)) if"), env)
    keep = E(grab(b, r"if \((f\.size > copyLen.*?)\) \{ remaining\.write\(f\.data\[copyLen\.\.\]\)"), env)
    return [n > 0, s >= 0, s < 1 << 40, n < 1 << 40, Not(And(c <= n, c <= s, c + If(keep, s - c, 0) == s))]


@model("stdx_http2_client_write_body", "net/http/stream_client.cj", 371, "status == Closed ||", "status == Closed &&",
       "body and trailers are written only on an open stream of a live engine", "closed/quit disjunction becomes conjunction")
def _(b, f):
    closed, quit_ = Bools("closed quit")
    g = grab(b, r"if \((status == Closed .*?\?\? false\))\) \{ return").replace("engineConn?.quit ?? false", "quit")
    if b.index("status == Closed") > b.index("writeRawBody("):
        return []
    return [Not(E(g.replace("status == Closed", "closed"), {"closed": closed, "quit": quit_})), Or(closed, quit_)]


@model("stdx_pem_parse_header", "crypto/common/pem_parser.cj", 132, "tempIndex > start &&", "tempIndex >= start &&",
       "PEM line slice satisfies start <= lineEnd <= size", "CR look-behind reads before the line start")
def _(b, f):
    t, s, n, p = Ints("tempIndex start size prev")
    env = {"tempIndex": t, "start": s, "content[tempIndex-1]": p}
    x = E(grab(b, r"lineEnd = (if .*?\} else \{ tempIndex \})"), env)
    return [s >= 0, t >= s, t < n, p >= 0, p <= 255, Not(And(x >= s, x <= n))]


def surrogate(b, rx, conv):
    h, l = BitVecs("rawNum1 rawNum2", 32)
    env = {"rawNum1": h, "rawNum2": l, "isHighSurrogate": lambda v: And(UGE(v, 0xD800), ULE(v, 0xDBFF)),
           "isLowSurrogate": lambda v: And(UGE(v, 0xDC00), ULE(v, 0xDFFF))}
    rej = E(grab(b, r"if \((!isHighSurrogate\(rawNum1\) \|\| !isLowSurrogate\(rawNum2\))\)"), env)
    for v in ("num1", "num2"):
        env[v] = E(grab(b, r"let " + v + r" = (rawNum\d & \w+)"), env)
    cp = E(grab(b, rx), env)
    return [Not(rej), cp != 0x10000 + (h - 0xD800) * 1024 + (l - 0xDC00)]


@model("stdx_json_escape", "encoding/json/native.cj", 813, "rawNum1 & 0x3FFu32", "rawNum1 & 0xFFFu32",
       "surrogate pair decodes to the exact supplementary code point", "high surrogate mask widened")
def _(b, f):
    return surrogate(b, r"let cp = (.*?) appendUtf8", 0)


@model("stdx_json_escape_local", "encoding/json/native.cj", 1373, "<< 10)", "<< 9)",
       "local-mode surrogate pair decodes to the exact code point", "shift 10 becomes 9")
def _(b, f):
    return surrogate(b, r"Rune\((\(.*? \+ 0x10000)\)\.toString", 0)


H2 = """NoError ProtocolError InternalError FlowControlError SettingsTimeout StreamClosed FrameSizeError RefusedStream
Cancel CompressionError ConnectError EnhanceYourCalm InadequateSecurity Http_1_1_Required""".split()
RFC = """NO_ERROR PROTOCOL_ERROR INTERNAL_ERROR FLOW_CONTROL_ERROR SETTINGS_TIMEOUT STREAM_CLOSED FRAME_SIZE_ERROR REFUSED_STREAM
CANCEL COMPRESSION_ERROR CONNECT_ERROR ENHANCE_YOUR_CALM INADEQUATE_SECURITY HTTP_1_1_REQUIRED""".split()


@model("stdx_http2_error_code", "net/http/utils2_0.cj", 173, "case Cancel => 8", "case Cancel => 9",
       "H2Error.code equals the RFC 9113 section 7 registry", "CANCEL encoded as 9")
def _(b, f):
    k = Int("error")
    return [k >= 0, k <= 13, table([(H2.index(n), int(v)) for n, v in re.findall(r"case (\w+) => (\d+)", b)], k) != k]


@model("stdx_http2_error_from_code", "net/http/utils2_0.cj", 197, "case 7 => Some(RefusedStream)", "case 7 => Some(Cancel)",
       "fromCode inverts the registry and rejects every other code", "code 7 decoded as CANCEL")
def _(b, f):
    k = Int("code")
    t = table([(int(n), H2.index(v)) for n, v in re.findall(r"case (\d+) => Some\((\w+)\)", b)], k)
    return [k >= 0, t != If(k <= 13, k, -1)]


@model("stdx_http2_rst_description", "net/http/stream_server2_0.cj", 343, '"REFUSED_STREAM"', '"CANCEL"',
       "RST_STREAM names match the RFC 9113 codes", "code 7 reported as CANCEL")
def _(b, f):
    k = Int("code")
    t = table([(int(n, 16), RFC.index(v)) for n, v in re.findall(r'case (0x\w+) => \("(\w+)"', b)], k)
    return [k >= 1, t != If(k <= 13, k, -1)]


@model("stdx_tls_sigscheme_name", "net/tls/tls_signature.cj", 74, '"rsa_pss_pss_sha512"', '"rsa_pss_rsae_sha512"',
       "every signature scheme renders to a distinct OpenSSL name", "PSS key type name aliased to RSAE")
def _(b, f):
    arms = re.findall(r'case (\w+) => "(\w+)"', b)
    names = sorted({v for _, v in arms})
    x, y = Ints("scheme1 scheme2")
    t = lambda k: table([(i, names.index(v)) for i, (_, v) in enumerate(arms)], k)
    return [x >= 0, x < y, y < len(arms), t(x) == t(y)]


@model("stdx_tls_encode_pss", "net/tls/native/provider_signature.c", 330, "emLen < hashLen + 2", "emLen < hashLen",
       "size_t layout never underflows: DB + H + 0xBC exactly fills EM", "minimum encoded length guard weakened")
def _(b, f):
    em, h, s = BitVecs("emLen hashLen saltSize", 64)
    env = {"emLen": em, "hashLen": h, "saltSize": s, "EVP_MAX_MD_SIZE": 64}
    r1 = E(grab(b, r"if \((hashLen == 0 \|\| .*?)\) \{ return 0"), env, True)
    env["dbLen"] = db = E(grab(b, r"size_t dbLen = (.*?);"), env, True)
    r2 = E(grab(b, r"if \((dbLen < saltSize \+ 1)\)"), env, True)
    return [ULT(em, 1 << 32), ULT(s, 1 << 31), Not(r1), Not(r2),
            Not(And(ULT(db, em), db + h + 1 == em, ULE(s + 1, db), ULE(h, 64)))]


@model("stdx_tls_sig_set_params", "net/tls/native/provider_signature.c", 680, "&& !c->mgf1Name[0]", "&& c->mgf1Name[0]",
       "PSS with a digest always ends with an MGF1 digest", "default-MGF1 condition inverted")
def _(b, f):
    p, d, m = Ints("padMode digest0 mgf1_0")
    g = E(grab(b, r"if \((c->padMode == RSA_PKCS1_PSS_PADDING && .*?)\) \{ CopyDigestName"),
          {"__c__": 1, "c->padMode": p, "RSA_PKCS1_PSS_PADDING": 6, "c->digestName[0]": d, "c->mgf1Name[0]": m})
    grab(b, r"CopyDigestName\(c->mgf1Name, sizeof\(c->mgf1Name\), (c->digestName)")
    return [d >= 0, m >= 0, p == 6, d != 0, If(g, d, m) == 0]


@model("stdx_tls_ecdsa_sign", "net/tls/native/provider_signature.c", 1090, "got > sigsize", "got > sigsize + 1",
       "remote signature copy length is within the effective capacity", "capacity check off by one")
def _(b, f):
    got, cap = BitVecs("got sigsize", 64)
    env = {"__c__": 1, "out": Bool("out"), "got": got, "sigsize": cap}
    bad = E(grab(b, r"if \((!out \|\| got <= 0)\)"), env)
    big = E(grab(b, r"if \((\(uint64_t\)got > sigsize.*?)\) \{ if"), env, True)
    return [cap > 0, Not(bad), Not(big), Not(And(got > 0, ULE(got, cap)))]


@model("stdx_tls_rsa_params", "net/tls/native/provider_keymgt.c", 401, "rsaBits >= 3072", "rsaBits >= 4096",
       "security strength follows SP 800-57 table 2 for every modulus size", "3072-bit boundary moved")
def _(b, f):
    n = BitVec("rsaBits", 32)
    x = E(grab(b, r"unsigned secureBits = (.*?);"), {"rsaBits": n}, True)
    r = BitVecVal(0, 32)
    for lo, v in ((2048, 112), (3072, 128), (7680, 192), (15360, 256)):
        r = If(UGE(n, lo), BitVecVal(v, 32), r)
    return [x != r]


@model("stdx_tls_ec_params", "net/tls/native/provider_keymgt.c", 442, "2 * nbytes + 10", "2 * nbytes + 6",
       "advertised ECDSA size bounds the longest DER signature", "DER overhead 10 becomes 6")
def _(b, f):
    n = Int("orderBits")
    env = {"__c__": 1, "orderBits": n}
    env["nbytes"] = E(grab(b, r"size_t nbytes = (.*?);"), env)
    mx = E(grab(b, r"size_t derSigMax = (.*?);"), env)
    content = 2 * (2 + n / 8 + 1)  # INTEGER content for an n-bit order: floor(n/8)+1 bytes
    return [n >= 160, n <= 571, mx < content + If(content < 128, 2, 3)]


@model("stdx_tls_key_match", "net/tls/native/provider_keymgt.c", 327, "a->ecPointLen != b->ecPointLen", "a->ecPointLen < b->ecPointLen",
       "memcmp/strcmp run only on equal lengths and two non-null names", "length inequality becomes <")
def _(b, f):
    x, y, p, q = Ints("lenA lenB nameA nameB")
    env = {"__c__": 1, "a->ecPointLen": x, "b->ecPointLen": y, "a->groupName": p, "b->groupName": q, "NULL": 0}
    r1 = E(grab(b, r"if \((a->ecPointLen .*?)\) \{ return 0"), env)
    r2 = E(grab(b, r"if \((\(a->groupName == NULL\) != .*?)\) \{ return 0"), env)
    grab(b, r"memcmp\(a->ecPoint, b->ecPoint, (a->ecPointLen)\)")
    cmp_ = E(grab(b, r"if \((a->groupName) && strcmp"), env)
    return [x >= 0, y >= 0, p >= 0, q >= 0, Not(r1), Or(x > y, And(Not(r2), cmp_ != 0, q == 0))]


def ac_init(b):
    t, p = Ints("type padMode")
    env = {"c->type": t, "c->padMode": p, "KEYLESS_KEY_TYPE_RSA": 1, "KEYLESS_KEY_TYPE_EC": 2, "RSA_PKCS1_PADDING": 1}
    tail = b[b.index("KeylessKeyUpRef(keydata)"):]
    rej = [E(g, env) for g in re.findall(r"if \((c->\w+ [!=<>]+ \w+)\) \{ return 0", tail)]
    return [t >= 0, p >= 0, *[Not(g) for g in rej], Not(And(t == 1, p == 1))]


@model("stdx_tls_ac_decrypt_init", "net/tls/native/provider_asymcipher.c", 300, "c->type != KEYLESS_KEY_TYPE_RSA",
       "c->type == KEYLESS_KEY_TYPE_EC", "init succeeds only for RSA keys with PKCS#1 v1.5 padding", "unknown key types accepted")
def _(b, f):
    return ac_init(b)


@model("stdx_tls_ac_encrypt_init", "net/tls/native/provider_asymcipher.c", 570, "c->padMode != RSA_PKCS1_PADDING",
       "c->padMode < RSA_PKCS1_PADDING", "init succeeds only for RSA keys with PKCS#1 v1.5 padding", "other padding modes accepted")
def _(b, f):
    return ac_init(b)


@model("stdx_tls_decrypt_callback", "net/tls/handshake.cj", 99, "if (plain.size > 0)", "if (plain.size >= 0)",
       "malloc count is positive and holds the whole plaintext", "zero-size allocation admitted")
def _(b, f):
    n, c, p = Ints("plainSize cipherLen ptr")
    k = E(grab(b, r"let allocCount = (if .*?\} else \{ \d+ \})"), {"plain.size": n})
    rej = E(grab(b, r"\|\| (ciphertextLen < 0 \|\| \(ciphertextLen > 0 && ciphertextPtr\.isNull\(\)\))"),
            {"ciphertextLen": c, "ciphertextPtr.isNull()": p == 0})
    return [n >= 0, Not(rej), Not(And(k >= 1, k >= n, c >= 0, Or(c == 0, p != 0)))]


@model("stdx_crypto_sm4_encrypt", "crypto/crypto/sm4.cj", 507, "SM4_BUFFER_SIZE + SM4_BLOCK_SIZE", "SM4_BUFFER_SIZE",
       "EVP update and final output fit writebuff", "one-block slack removed")
def _(b, f):
    n, bs, i, o = Ints("bufSize block inLen outLen")
    env = {"SM4_BUFFER_SIZE": n, "SM4_BLOCK_SIZE": bs}
    rd, wr = [E(grab(b, r"var " + v + r" = Array<Byte>\((.*?), repeat"), env) for v in ("readbuff", "writebuff")]
    # EVP_EncryptUpdate may emit inl + block_size - 1 bytes; EVP_EncryptFinal_ex at most one block.
    return [bs == 16, n >= bs, i >= 0, i <= rd, Or(And(o >= 0, o <= i + bs - 1), And(o >= 0, o <= bs)), o > wr]


@model("stdx_json_stream_segment", "encoding/json/stream/json_reader.cj", 761, "if (i == limit) { break } let nextByte",
       "if (i > limit) { break } let nextByte", "structural byte read is inside the buffered window", "limit test == becomes >")
def _(b, f):
    i, l = Ints("i limit")
    stop = E(grab(b, r"if \((i [=>]+ limit)\) \{ break \} let nextByte = buffer\[i\] i\+\+"), {"i": i, "limit": l})
    return [i >= 0, i <= l, Not(stop), Not(And(i < l, i + 1 <= l))]


@model("stdx_tar_root_len", "compress/tar/extension_func.cj", 155, "raw.size > 2 &&", "raw.size > 1 &&",
       "drive-root length never exceeds the path", "third-byte guard off by one")
def _(b, f):
    n, r1, sl = Int("size"), Int("raw1"), Bool("slash2")
    env = {"raw.size": n, "raw[1]": r1, "isSlash": lambda _x: sl, "raw[2]": Int("raw2")}
    drive = E(grab(b, r"\{ let raw = .*? \} if \((raw\.size > 1 && raw\[1\] == b':')\)"), env)
    three = E(grab(b, r"if \((raw\.size > \d && isSlash\(raw\[2\]\))\) \{ return 3"), env)
    return [n >= 0, drive, If(three, 3, int(grab(b, r"return 3 \} return (\d)"))) > n]


@model("stdx_json_number_system", "encoding/json/native.cj", 632, "byte <= b'f'", "byte <= b'g'",
       "digit predicates accept exactly the digits of their radix", "hex upper bound becomes 'g'")
def _(b, f):
    c = BitVec("byte", 8)
    rg = lambda a, z: And(ULE(ord(a), c), ULE(c, ord(z)))
    want = {"Binary": rg("0", "1"), "Octal": rg("0", "7"), "Decimal": rg("0", "9"),
            "Hex": Or(rg("0", "9"), rg("a", "f"), rg("A", "F"))}
    return [Or(*[E(grab(b, r"case " + k + r" => return \{ ?byte: Byte => (.*?) ?\}"), {"byte": c}, True) != w for k, w in want.items()])]


@model("stdx_http2_write_frame", "net/http/http_server2_0.cj", 887, "> remoteWindow.load())", "> remoteWindow.load() + 1)",
       "connection send window never becomes negative", "window check off by one")
def _(b, f):
    p, w = BitVecs("payloadLen window", 64)
    g = E(grab(b, r"if \((frame\.payloadLen > remoteWindow\.load\(\).*?)\) \{ if"), {"frame.payloadLen": p, "remoteWindow.load()": w})
    dec = E(grab(b, r"remoteWindow\.fetchSub\((.*?)\) f\."), {"frame.payloadLen": p})
    return [p >= 0, p < 1 << 24, w >= 0, w < 1 << 31, Not(g), w - dec < 0]


@model("stdx_zlib_decompress_read", "compress/zlib/zlib_stream.cj", 366, "min(outBuf.size - outBufCursor,", "min(outBuf.size,",
       "inflate output window stays inside outBuf", "remaining-space subtraction removed")
def _(b, f):
    n, c, m, p = BitVecs("size cursor MAX produced", 64)
    env = {"outBuf.size": n, "outBufCursor": c, "MAX_BUFFER_LENGTH_OUT": m, "min": zmin}
    loop = E(grab(b, r"while \((outBufCursor < outBuf\.size) &&"), env)
    k = E(grab(b, r"singleOutLen = (min\(.*?\)) let"), env)
    return [n >= 0, n < 1 << 40, c >= 0, m > 0, m < 1 << 32, loop, p >= 0, p <= k, Not(And(k > 0, c + p <= n))]


@model("stdx_tar_pax_dispatch", "compress/tar/tar_header.cj", 74, '"ctime" => cTime', '"ctime" => aTime',
       "each standard PAX keyword writes its own header field", "ctime stored into aTime")
def _(b, f):
    keys = "path size mode uid gid mtime linkpath uname gname atime ctime devmajor devminor".split()
    fields = "name size mode uid gid mTime linkName uName gName aTime cTime devMajor devMinor".split()
    k = Int("key")
    t = table([(keys.index(a), fields.index(v)) for a, v in re.findall(r'case "(\w+)" => (\w+) =', b)], k)
    return [k >= 0, k < len(keys), t != k]


@model("stdx_actors_macro_error", "actors/macros/macro_errors.cj", 39, '"@Receiver macro: must be used inside an @Actor macro."',
       '"@Actor macro: must be used inside an @Actor macro."', "each diagnostic names the macro family of its constructor",
       "receiver diagnostic attributed to @Actor")
def _(b, f):
    fam = {"Actor": "@Actor macro:", "Recei": "@Receiver macro:", "Macro": "Macro options:"}
    pre = list(fam.values())
    arms = re.findall(r'case (\w+)(?:\(\w+\))? => "((?:@\w+ macro|Macro options):)', b)
    if len(arms) != len(re.findall(r"\bcase ", b)):
        raise LookupError("unparsed MacroError arm")
    k = Int("ctor")
    want = table([(i, pre.index(fam[n[:5]])) for i, (n, _) in enumerate(arms)], k)
    got = table([(i, pre.index(v)) for i, (_, v) in enumerate(arms)], k)
    return [k >= 0, k < len(arms), want != got]


@model("stdx_json_stream_skip", "encoding/json/stream/json_reader.cj", 308, "case BeginArray => skipArray() case BeginObject",
       "case BeginArray => skipObject() case BeginObject", "top-level and post-name dispatch skip the token that was peeked",
       "array token skipped as an object")
def _(b, f):
    kinds, acts = "JsonString BeginArray BeginObject".split(), "skipString skipArray skipObject".split()
    k, inner = Int("token"), Bool("after_name")
    cut = b.index("skipName()")
    t = [table([(kinds.index(a), acts.index(v)) for a, v in re.findall(r"case (\w+) => (skip\w+)\(\)", s) if a in kinds], k)
         for s in (b[:cut], b[cut:])]
    return [k >= 0, k <= 2, If(inner, t[1], t[0]) != k]
