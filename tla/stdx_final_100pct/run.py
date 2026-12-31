#!/usr/bin/env python3
"""Wave 28. Recompute stdx coverage, bind declarations, and check local models."""
import os
os.environ.setdefault("TMPDIR", __import__("tempfile").gettempdir())
import sys
sys.dont_write_bytecode = True
import base64
from collections import Counter, deque
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
import runpy

import z3 as z

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("STDX_ROOT", "/root/cj_build/wt_010_perf_stdx"))
FORMAL = Path(os.environ.get("FORMAL_ROOT", str(HERE.parents[1])))
REPO = "cangjie-stdx"
REV = "dcdb1b6ea822827579028bf3c037e45c2eef8064"
MANIFEST = HERE / "anchors.json"
stats = Counter()
rows = {}
obligations = set()


def require(condition, why):
    if not condition:
        raise AssertionError(why)


def inventory():
    # Use the same nested schema and repository alias resolution as cjcj-formal.
    parser = runpy.run_path(str(FORMAL / "scripts/check_source_anchors.py"))
    paths = {str(p.relative_to(ROOT)) for p in (ROOT / "src/stdx").rglob("*.cj")
             if p.is_file() and not p.name.endswith(("_test.cj", "_test_helper.cj"))
             and not {"test", "tests", "testdata"}.intersection(p.relative_to(ROOT).parts)}
    skip = {
        MANIFEST.resolve(),
        FORMAL / "tla/stdlib_stdx_tools_top_l0_symbols/anchors.json",
    }
    inventories = sorted(p for p in FORMAL.rglob("anchors.json") if p.resolve() not in skip and "top_l0" not in p.parent.name)
    covered = set()
    for p in inventories:
        entries = parser["extract_entries"](json.loads(p.read_text()), str(p))
        covered.update(str(Path(e["file"])) for e in entries if e["repo"] == "stdx")
    covered &= paths
    require(covered, "missing cjcj-formal stdx baseline")
    previous = covered
    summary = {"cjcj-formal": dict(distinct=len(covered), added=len(covered))}
    print(f"cjcj-formal: {len(inventories)} manifests, {len(covered)} files")
    print(f"production={len(paths)} previous={len(previous)} remaining={len(paths-previous)}")
    return paths, previous, summary


def uncomment(raw):
    # Maintain declaration lines. Quoted strings are retained for literal checks.
    pattern = r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/'
    return re.sub(pattern, lambda m: "\n" * m[0].count("\n") if m[0].startswith("/")
                  else m[0], raw, flags=re.S)


def source(model, key, symbols, *fragments):
    path = "src/stdx/" + key + ".cj"
    require(path not in rows, f"duplicate binding {path}")
    raw = (ROOT / path).read_bytes()
    code = uncomment(raw.decode().replace("\r\n", "\n"))
    package = ".".join(Path(path).parts[1:-1])
    require(re.findall(r"(?m)^package ([\w.]+)", code) == [package], path)
    structural = model == "packages"
    if structural:
        require(code.strip() == "package " + package, path)
    names = symbols.split()
    lines = {}
    overloads = {}
    for name in names:
        kind = "package" if structural else r"(?:func|prop|class|struct|interface|enum|const|let|type)"
        decl = re.compile(r"^\s*(?:(?:public|private|internal|protected|static|abstract|open|"
                          r"override|mut|unsafe|foreign|operator)\s+)*" + kind
                          + r"\s+" + re.escape(name) + r"(?![\w.])")
        hits = [i for i, line in enumerate(code.splitlines(), 1) if decl.match(line)]
        require(hits and name not in lines, (path, name, hits))
        lines[name] = hits[0]
        if len(hits) > 1:
            overloads[name] = hits
    require(names and (structural or fragments), path)
    for fragment in fragments:
        require(fragment in code, (path, fragment))
    rows[path] = dict(repo=REPO, file=path, model=model, symbols=names, lines=lines,
                      sha256=sha256(raw).hexdigest(), new_to_baseline=True,
                      kind="package" if structural else "declaration")
    if overloads:
        rows[path]["declaration_lines"] = overloads
    return code


def match(pattern, text):
    m = re.search(pattern, text)
    require(m is not None, pattern)
    return m[1]


def number(code, name):
    return int(match(r"\b" + name + r"(?:\s*:\s*\w+)?\s*=\s*(-?\d+)\b", code))


def prove(name, domain, claim, broken=None):
    """Reject a violation of the claim. Demand a real violation for each control."""
    require(name not in obligations, name)
    obligations.add(name)
    s = z.Solver()
    s.set(timeout=10000)
    s.add(*domain)
    require(s.check() == z.sat, f"{name} domain unsatisfiable or unknown")
    s.push()
    s.add(z.Not(claim))
    result = s.check()
    if result != z.unsat:
        raise AssertionError((name, s.model() if result == z.sat else s.reason_unknown()))
    s.pop()
    stats["proofs"] += 1
    if broken is not None:
        s.add(z.Not(broken))
        require(s.check() == z.sat, f"surviving or undecided mutant {name}")
        witness = s.model()
        require(z.is_false(witness.eval(broken, model_completion=True))
                and z.is_true(witness.eval(claim, model_completion=True)), name)
        stats["rejected"] += 1
        print("  REJECT", name, " ".join(str(witness).split()))


def explore(name, start, transitions, invariant, events):
    """Compute reachable closure. Require each designated event to be reachable."""
    queue = deque([start])
    seen = {start}
    labels = set()
    edges = 0
    while queue:
        state = queue.popleft()
        require(invariant(*state), (name, state))
        for event, nxt in transitions(*state):
            edges += 1
            labels.add(event)
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    require(labels == set(events.split()) and len(seen) > 1, (name, labels))
    stats.update(machines=1, states=len(seen), edges=edges)
    print(f"  FSM {name}: {len(seen)} states, {edges} transitions")
    return seen


def packages():
    names = set()
    for key in ("compress", "crypto", "encoding", "net", "serialization", "unittest", "effect/unused"):
        path = key + "/" + key.split("/")[-1]
        package = "stdx." + key.replace("/", ".")
        source("packages", path, package)
        names.add(package)
        directory = ROOT / "src/stdx" / key
        if key == "effect/unused":
            require(any("package stdx.effect\n" in p.read_text()
                        for p in directory.parent.glob("*.cj")), key)
        else:
            require(any(p.parent != directory and "package " + package + "." in p.read_text()
                        for p in directory.rglob("*.cj")), key)
    require(len(names) == 7, names)


def path_setup():
    code = source("path_setup", "stdx", "setOpenSslPath formatOpenSslPathError",
                  "CJ_OpenSSL_SetPath(cryptoPathCStr.value, sslPathCStr.value) != 1",
                  "formatOpenSslPathError(cryptoPathStr, sslPathStr, e.message)")
    order = [code.index(f"{x}PathStr = canonicalize({x}Path)") for x in ("crypto", "ssl")]
    require(order[0] < order[1] < code.index("if (CJ_OpenSSL_SetPath"), order)
    # Which version of each path is available at each failure site?
    def step(stage, crypto, ssl):
        if stage < 3:
            yield "error", (4, crypto, ssl)
            yield "advance", (stage + 1, True, stage >= 1)
    explore("path diagnostic", (0, False, False), step,
            lambda i, a, b: (not b or a) and (i == 4 or (a, b) == (i >= 1, i >= 2)),
            "advance error")
    status = z.Int("status")
    prove("native success code", [], (status != 1) == z.Or(status <= 0, status > 1),
          (status <= 0) == (status != 1))


C = "crypto/common/"
X = "crypto/x509/"
T = "net/tls/"
U = "unittest/concurrent/"


def kits():
    for prefix, stem, implementation in [(C, "Crypto", "crypto/kit/default_crypto_kit"),
                                          (T + "common/", "Tls", T + "default_tls_kit")]:
        name = stem + "Kit"
        spec = source("kits", prefix + stem.lower() + "_kit",
                      f"{name} setGlobal{name} getGlobal{name}",
                      f"global{name}: ?{name} = None", f"global{name} = kit",
                      f"global{name} ?? throw")
        impl = source("kits", implementation, "Default" + name,
                      f"Default{name} <: {name}", f"setGlobal{name}(Default{name}())")
        def api(code):
            return Counter(re.findall(r"func (\w+\([^\n]*?\): [\w<>]+)", code))
        methods = api(spec.split("var global")[0])
        require(methods == api(impl) and len(methods) == (11 if stem == "Crypto" else 3),
                (name, methods, api(impl)))
        if stem == "Tls":
            for role in ("Server", "Client"):
                for snippet in (f"config as Tls{role}Config", f"s as Tls{role}Session",
                                f"TlsSocket.{role.lower()}("):
                    require(snippet in impl, snippet)
        else:
            require("certificateFromPem(text: String): Array<Certificate>" in impl and
                    "X509Certificate.decodeFromPem(text).map" in impl and
                    "SecureRandom()" in impl, name)

    # Sequential abstract registry, distinguishing the two independent slots.
    def step(a, b, queried, result):
        for value in (1, 2):
            yield "setCrypto", (value, b, None, None)
            yield "setTls", (a, value, None, None)
        for idx, slot in enumerate((a, b)):
            yield "read" if slot else "throw", (a, b, idx, slot or -1)
    explore("kit registration", (0, 0, None, None), step,
            lambda a, b, q, r: r is None if q is None else r == ((a, b)[q] or -1),
            "setCrypto setTls read throw")
    source("kits", C + "certificate", "Certificate", "public interface Certificate {}")
    source("kits", T + "common/tls_common", "TlsConfig TlsSession TlsConnection",
           "certificate: ?(Array<Certificate>, PrivateKey)", "public interface TlsSession {}",
           "func handshake(timeout!: ?Duration): TlsHandshakeResult")
    # Supporting declaration, already anchored by an earlier inventory.
    cert = uncomment((ROOT / "src/stdx/crypto/x509/certificate.cj").read_text())
    require("public class X509Certificate <: Certificate &" in cert, "certificate type")
    role, config, session = z.Ints("role config session")
    accepted = z.And(config == role, z.Or(session == -1, session == role))
    valid = z.Or(*[z.And(role == i, config == i, z.Or(session == -1, session == i))
                   for i in (0, 1)])
    prove("role preserving dispatch", [role >= 0, role <= 1], accepted == valid,
          (config == role) == valid)


def pem():
    source("pem", C + "pem", "Pem encode decode", "format(items)", "Pem(parsePem(text.toArray()))")
    entry = source("pem", C + "pem_entry", "PemEntry HeadersIterator next",
                   "public let body: ?DerBlob", "Pem([this]).encode()", "headers[index][0] == name",
                   "index++\n                return value")
    formatter = source("pem", C + "pem_formatter", "format formatEntry formatBase64 LINE_FEED",
                       'const LINE_FEED = "\\n"', "if (let Some(body) <- entry.body)",
                       "min(startIndex + lineWidth, blob.size)", "startIndex = endIndex")
    parser = source("pem", C + "pem_parser", "parsePem validateLabel searchEnd trimInnerSpaces",
                    "concat3(CLOSE_ARRAY, label.toArray(), END_ARRAY)", "if (text.isEmpty())",
                    "Some(DerBlob(bytes))",
                    "i == 0 || i == label.size - 1 || prevIsSpaceOrHyphen",
                    "fromBase64String(text)", "current = afterEnd")
    width = number(formatter, "lineWidth")
    require(width == 64 and formatter.count("result.append(LINE_FEED)") == 5, "PEM lines")
    begin, end, suffix = [match(r'const PEM_' + key + r' = "([^"]+)"', parser)
                          for key in ("BEGIN_PREFIX", "END_PREFIX", "SUFFIX")]
    i, n = z.Ints("start total")
    def chunk(stop):
        return z.And(i < stop, stop <= n, stop - i <= 64, z.Or(stop == n, stop - i == 64))
    prove("PEM line progress", [0 <= i, i < n, i <= 2**63 - 1 - width],
          chunk(z.If(i + width > n, n, i + width)), chunk(i + width))
    b64 = (ROOT / "src/stdx/encoding/base64/base64_string.cj").read_text()
    require('return toBase64(data)' in b64 and re.search(r'if \(n <= 0\) \{\s*return ""', b64),
            "zero-length base64")
    def label_step(state, nonempty, last_sep, bad):
        for symbol in ("word", "space", "hyphen", "illegal"):
            sep = symbol in ("space", "hyphen")
            invalid = symbol == "illegal"
            dest = ("bad" if state == "bad" or invalid or (sep and state != "word")
                    else "sep" if sep else "word")
            yield symbol, (dest, True, sep, bad or invalid or
                                                 (sep and (not nonempty or last_sep)))
    explore("label grammar", ("start", False, False, False), label_step,
            lambda state, used, sep, bad: (state in ("start", "word")) == (not bad and not sep),
            "word space hyphen illegal")
    def encode(label, body):
        payload = base64.b64encode(body).decode() if body is not None else ""
        lines = [payload[j:j + width] for j in range(0, len(payload), width)]
        return "\n".join([begin + label + suffix, *lines, end + label + suffix, ""])

    def read(text):
        head, *lines, tail = text.splitlines()
        label = head[len(begin):-len(suffix)]
        require(tail == end + label + suffix, "mismatched end")
        payload = "".join(lines)
        if not payload:
            return None
        return label, base64.b64decode(payload, validate=True)
    labels = re.findall(r'let LABEL_\w+: String = "([^"]+)"', entry)
    require(len(labels) == len(set(labels)) == 13, labels)
    for label in labels:
        require(re.fullmatch(r"[!-,.-~]+(?:[ -][!-,.-~]+)*", label), label)
        for size in range(1, 146):
            data = bytes(range(size))
            require(read(encode(label, data)) == (label, data), (label, size))
    empty = encode("CERTIFICATE", None)
    require(empty == encode("CERTIFICATE", b"") and read(empty) is None, empty)
    print("  OBSERVE optional and zero-length PEM bodies encode identically and fail to parse")
    for headers in product("aAb", repeat=5):
        pos, selected = 0, []
        while pos < len(headers):
            if headers[pos] == "a":
                selected.append(pos)
            pos += 1
        require(selected == [k for k, h in enumerate(headers) if h == "a"], headers)
    builder = source("pem", C + "utils", "ArrayBuilder append grow",
                     "if (tSize == items.size)", "(items.size * ALPHA / BETA) + 1",
                     "items.copyTo(newArray, 0, 0, items.size)", "items[tSize] = Some(item)")
    a, b = number(builder, "ALPHA"), number(builder, "BETA")
    cap, size = z.Ints("capacity used")
    grow = z.If(size == cap, cap * a / b + 1, cap)
    prove("builder append capacity", [0 <= size, size <= cap, cap * a < 2**63],
          z.And(size + 1 <= grow, grow <= 2**63 - 1), size + 1 <= z.If(size == cap, cap*a/b, cap))


def wrappers():
    source("wrappers", C + "keys", "Key PublicKey PrivateKey DHParameters",
           "func encodeToPem(): PemEntry", "interface PublicKey <: Key",
           "interface PrivateKey <: Key", "interface DHParameters <: Key")
    dispatch = source("wrappers", "crypto/keys/keys",
                      "isPrivateKey isEncrypted isPublicKey isDHParameters",
                      "entry.label == PemEntry.LABEL_ENCRYPTED_PRIVATE_KEY")
    def category(name):
        return set(re.findall(r"LABEL_(\w+)", match(r"func " + name + r"\([^{]+\{([^}]+)", dispatch)))
    private, public, dh = map(category, ("isPrivateKey", "isPublicKey", "isDHParameters"))
    encrypted = category("isEncrypted")
    require(len(private) == 6 and encrypted < private and len(encrypted) == 1
            and len(private | public | dh) == 8, "label partition")
    constants = set(re.findall(r"let LABEL_(\w+):", (ROOT / "src/stdx/crypto/common/pem_entry.cj").read_text()))
    require(private | public | dh <= constants, constants)
    for family in ("ECDSA", "RSA", "SM2"):
        code = source("wrappers", "crypto/keys/" + family.lower(),
                      f"{family}PrivateKey {family}PublicKey encodeToPem",
                      f"class {family}PrivateKey <: PrivateKey", f"class {family}PublicKey <: PublicKey",
                      "case Some(password) => PemEntry(PemEntry.LABEL_ENCRYPTED_PRIVATE_KEY")
        parts = code.split("class " + family + "PublicKey")
        labels = [re.findall(r"PemEntry\(PemEntry.LABEL_(\w+),", section) for section in parts]
        require(len(labels[0]) == 2 and labels[0][0] in private - encrypted and
                labels[0][1] in encrypted and labels[1] == ["PUBLIC_KEY"] and
                public == set(labels[1]), (family, labels))
    for file, symbols, category_set, predicate in [
        ("keys", "GeneralDHParameters encodeToPem decodeFromPem", dh, "isDHParameters"),
        ("key_info", "encodePublicKeyToPem decodePublicKeyFromPem", public, "isPublicKey"),
    ]:
        code = source("wrappers", X + file, symbols, f"if ({predicate}(entry))",
                      "if (let Some(v) <- entry.body)")
        require(match(r"PemEntry\(PemEntry.LABEL_(\w+),", code) in category_set, file)
    # Exhaustive prefixes of length up to three. The selected index stays
    # fixed once the first matching entry with a present body has been seen.
    def scan(prefix, first):
        if len(prefix) == 3:
            return
        for label, body in product(("PUBLIC_KEY", "PRIVATE_KEY", "DH_PARAMETERS"), (True, False)):
            take = first is None and label in public and body
            yield "take" if take else "skip", (prefix+((label, body),), len(prefix) if take else first)
    def first_match(prefix, first):
        wanted = ("PUBLIC_KEY", True)
        return first == (prefix.index(wanted) if wanted in prefix else None)
    explore("public label selection", ((), None), scan, first_match, "take skip")

    spec = source("wrappers", C + "random_generator", "RandomGenerator nextBits nextBytes",
                  "func nextBits(bits: UInt64): UInt64", "func nextBytes(bytes: Array<Byte>): Unit")
    impl = source("wrappers", "crypto/crypto/secure_random", "SecureRandom nextBits nextBytes",
                  "SecureRandom <: RandomGenerator", "if (bits > 64)", "if (bits == 0)",
                  "nextBytes((Int32(bits) - 1) / 8 + 1)", "if (length <= 0)")
    require(all(sig.strip() in impl for sig in spec.splitlines() if "func " in sig), "generator API")
    bits = z.Int("bits")
    def allocation(count):
        return z.And(count >= 1, count <= 8, 8 * (count - 1) < bits, bits <= 8 * count)
    prove("byte request rounding", [1 <= bits, bits <= 64], allocation((bits-1)/8+1),
          allocation(bits/8))

    source("wrappers", "crypto/keys/native", "ExceptionData hasException throwException clear",
           "!message.isNull() || !constMessage.isNull()", "CRYPTO_free(message)", "message = CPointer()")
    owned, constant = z.Bools("owned constant")
    selected = z.If(owned, 1, z.If(constant, 2, 0))
    prove("exception fallback", [], (selected != 0) == z.Or(owned, constant),
          (selected != 0) == z.And(owned, constant))
    def clear(allocated, borrowed, freed):
        yield "clear", (False, borrowed, freed + int(allocated))
        yield "inspect", (allocated, borrowed, freed)
    explore("owned diagnostic", (True, True, 0), clear,
            lambda own, borrowed, frees: borrowed and int(own) + frees == 1, "clear inspect")


def der():
    enc = source("der", X+"der", "DerField formDerType formDerLength",
                 "first = (first << 1) | pc", "first = (first << 5) | UInt8(identifier)",
                 "if (identifier <= 30)", "if (length <= 127)", "length = length >> 8",
                 "arr.add(UInt8(count | 0x80))", "arr.reverse()")
    dec = source("der", X+"der_parser", "parseDerType parseDerLength parseDerObjId",
                 "first & 0x1fu8", "first >> 6", "(first & 0x20u8) == 0",
                 "result = (result << 8) | Int64(body[offset])", "if (count > maxDerLength)",
                 "if (result < (1 << (8 * (count - 1))))", "firstPair - 40", "firstPair - 80")
    types = source("der", X+"der_type", "DerType DerClass",
                   "derClass == other.derClass && typeIdentifier == other.typeIdentifier && primitive == other.primitive")
    for i, kind in enumerate(("Universal", "Application", "ContextSpecific", "Private")):
        require(f"case {kind} => {i}" in enc and f"case {i} => {kind}" in dec, kind)
    tags = re.findall(r"static let (\w+) = DerType\((\w+), (\d+)(, primitive: false)?\)", types)
    require(len(tags) == 13 and all(int(t[2]) <= 30 for t in tags), tags)
    cls, pc, tag = z.BitVecs("class constructed tag", 8)
    octet = (((cls << 1) | pc) << 5) | tag
    def unpack(b):
        return z.And(z.LShR(b, 6) == cls, ((b & 32) == 0) == (pc == 0), (b & 31) == tag)
    domain = [z.ULE(cls, 3), z.ULE(pc, 1), z.ULE(tag, 30)]
    prove("short tag inversion", domain, unpack(octet), unpack((((cls << 2) | pc) << 5) | tag))
    require(("VERSION_TYPE", "ContextSpecific", "0", ", primitive: false") in tags, tags)
    version = (((2 << 1) | 1) << 5) & 255
    require(version == 0xA0 and (version >> 6) == 2, version)
    # Positive Int64 shifts have the same bits as logical shifts in this domain.
    limit = number(dec, "maxDerLength")
    require(limit == 7, limit)
    require("UInt8(length & 0xff)" in enc and "count | 0x80" in enc
            and "first & 0x7f" in dec, "DER length count")
    length = z.BitVec("length", 64)
    prove("short length", [z.ULE(length, 127)], (length & 127) == length)
    for count in range(1, limit + 1):
        domain = [z.UGE(length, max(128, 256**(count-1))), z.ULT(length, 256**count)]
        digits = [z.LShR(length, 8*j) & 255 for j in range(count)]
        value = z.BitVecVal(0, 64)
        for digit in reversed(digits):
            value = (value << 8) | digit
        prove(f"long length {count} octets", domain,
              z.And(value == length, value >= 128, value >= 256**(count-1),
                    digits[-1] > 0, z.LShR(length, 8*count) == 0),
              value - digits[0] == length if count == 2 else None)

    source("der", X+"oid", "Oid", 'collectString<UInt64>(delimiter: ".")',
           "identifier == other.identifier")
    oids = source("der", X+"oid_principals", "PrincipalOids", 'COMMON_NAME: Oid = Oid("2.5.4.3")')
    source("der", X+"der_principal", "fieldById fields filterNotNone",
           "if (id == oid)", "return parser()", "idParser.parseDerObjId()", "|> filterNotNone")
    oid_values = re.findall(r'Oid\("([\d.]+)"\)', oids)
    require(len(oid_values) == len(set(oid_values)) == 22, oid_values)
    a, b = z.Ints("first_arc second_arc")
    pair = 40*a + b
    def decode_pair(cut):
        first = z.If(pair < 40, 0, z.If(pair < cut, 1, 2))
        return z.And(first == a, pair - 40*first == b)
    prove("OID leading arcs", [a >= 0, a <= 2, b >= 0, z.Or(a == 2, b < 40), pair < 2**64],
          decode_pair(80), decode_pair(81))
    for oid in oid_values:
        parts = list(map(int, oid.split(".")))
        require(".".join(map(str, parts)) == oid and 0 <= parts[0] <= 2 and
                (parts[0] == 2 or parts[1] < 40), oid)
        for entries in product((None, oid, "other"), repeat=4):
            found = next((i for i, v in enumerate(entries) if v is not None and v == oid), None)
            require(found == (entries.index(oid) if oid in entries else None), entries)


def x509():
    source("x509", C+"der_blob", "DerBlob body hashCode", "content.clone()",
           "this.content == other.content", "hash = hash * 31 + content[index].hashCode()")
    source("x509", X+"signature", "Signature signatureValue hashCode", "this.signature_ = signature",
           "this.signatureValue == other.signatureValue", "this.signatureValue.hashCode()")
    csr = source("x509", X+"csr_blob", "X509CsrBlob SIGNATURE_OFFSET ATTRIBUTES_OFFSET",
                 "csrInfo.size != 4 || wholeCsr.size != 3", "signatureBit.size <= 1 || signatureBit[0] != 0",
                 "Signature(DerBlob(signatureBit[1..]))", "content.hashCode()")
    outer = [number(csr, k+"_OFFSET") for k in ("CSR_INFO", "ALGORITHM_INFO", "SIGNATURE")]
    inner = [0] + [number(csr, k+"_OFFSET") for k in ("SUBJECT", "PUBLIC_KEY", "ATTRIBUTES")]
    require(outer == list(range(3)) and inner == list(range(4)), "CSR field layout")
    size, idx = z.Ints("size index")
    prove("CSR payload projection", [size > 1, idx >= 0, idx < size-1],
          z.And(idx+1 > 0, idx+1 < size), z.And(idx+2 > 0, idx+2 < size))
    h, k, u, v = z.BitVecs("hashA hashB elemA elemB", 64)
    prove("equal blobs preserve wrapping hash step", [h == k, u == v],
          h*31+u == k*31+v, h*31+u == k*30+v)

    serial = source("x509", X+"serial_number", "SerialNumber toString", "length == 0",
                    "serialNumber.size == 0", "serialNumber.clone()", 'elem.format("02X")')
    bound = int(match(r"length > (\d+)", serial))
    require(f"serialNumber.size > {bound}" in serial, "serial checks")
    prove("serial display width", [1 <= size, size <= bound],
          z.And(2*size >= 2, 2*size <= 40), 2*size < 40)
    require(len({f"{i:02X}" for i in range(256)}) == 256, "hex byte encoding")
    guard = "IPAddress.size != IPV4_SIZE && IPAddress.size != IPV6_SIZE"
    source("x509", X+"certificate_info", "X509CertificateInfo", guard, "this.IPAddresses = IPAddresses")
    source("x509", X+"csr", "X509CertificateRequestInfo setAttributes", guard,
           "this.IPAddresses = IPAddresses.clone()", "addName(names, GEN_IPADD, ipAddressToString(ipAddress))")
    code = source("x509", X+"utils", "formIpv6 ipAddressToString",
                  "case 4 => return", "case 16 => return formIpv6(ipAddress)",
                  "ipAddress[UNIT_SIZE * i]", "ipAddress[UNIT_SIZE * i + 1]")
    constants = (ROOT / "src/stdx/crypto/x509/certificate.cj").read_text()
    lengths = [number(constants, name) for name in ("IPV4_SIZE", "IPV6_SIZE")]
    groups, unit = number(code, "IPV6_STR_LEN"), number(code, "UNIT_SIZE")
    require(lengths == [4, 16] and groups*unit == 16, "IP widths")
    def belongs(i):
        return z.And(i >= 0, i < groups, z.Or(unit*i == idx, unit*i+1 == idx))
    prove("IPv6 pair coverage", [0 <= idx, idx < lengths[1]], belongs(idx/unit), belongs(idx/3))
    names = "CJ_FAIL CJ_NEED_READ CJ_NEED_WRITE CJ_OK"
    native = source("x509", X+"native", names, "const CJ_OK: Int32")
    codes = [number(native, x) for x in names.split()]
    require(len(set(codes)) == 4 and codes[-1] > 0 and max(codes[:-1]) < 0, codes)
    status = z.Int("native_status")
    prove("native status partition", [z.Or(*[status == x for x in codes])],
          (status == codes[3]) == (status > 0), (status == codes[3]) == (status != codes[0]))


def tls():
    source("tls", T+"bridge", "Bridge register remove findByStream",
           "mapper.add(bridge.ssl.toUIntNative(), bridge)", "v.socket == bridge.socket",
           "current.sameStore(store)", "count += n", "if (n == 1) { None } else { Some((store, n - 1)) }",
           "mapper.get(ssl.toUIntNative())")
    source("tls", T+"keylog", "keylogCallback", "Bridge.findByStream(ssl)",
           "if (let Some(callback) <- bridge.keylogCalback)")
    # Same context and store, three distinct live identifiers, balanced lifetimes.
    # The third slot has no callback. Only count dispatch events.
    def step(live, refs, notified):
        for i in range(3):
            bit = 1 << i
            if live & bit:
                yield "remove", (live ^ bit, 0 if refs == 1 else refs-1, 0)
            else:
                yield "register", (live | bit, refs+1, 0)
            fires = bool(live & bit) and i != 2
            yield "dispatch" if fires else "skip", (live, refs, bit if fires else 0)
    explore("bridge lifetime", (0, 0, 0), step, lambda live, refs, notified:
            refs == live.bit_count() and (notified & live & 3) == notified,
            "register remove dispatch skip")
    refs = z.Int("refs")
    def decrement(n):
        return z.And(n >= 0, n+1 == refs, (n == 0) == (refs == 1))
    prove("bridge count removal", [1 <= refs, refs < 2**63],
          decrement(z.If(refs == 1, 0, refs-1)), decrement(z.If(refs <= 2, 0, refs-1)))

    source("tls", T+"context", "TlsContext withContext close isClosed",
           "synchronized(sslLock)", "if (instance.isNull())", "free(instance)",
           "ExceptionData.free(exception)", "this.instance = CPointer()", "this.exception = CPointer()")
    def lifetime(opened, frees, called):
        if opened:
            yield "close", (False, frees+1, False)
            yield "call", (True, frees, True)
        else:
            yield "repeat", (False, frees, False)
            yield "throw", (False, frees, False)
    explore("locked context", (True, 0, False), lifetime,
            lambda opened, frees, called: frees == 1-int(opened) and (not called or opened),
            "close repeat call throw")
    config = source("tls", T+"tls_config", "setRequestedHostName setHostNameForVerify",
                    "CJ_TLS_SetHostName(stream, cstring.value)",
                    "CJ_TLS_SetHostNameForVerify(stream, cstring.value)")
    setters = config.split("private func ")[1:]
    require(len(setters) == 2, "hostname setters")
    for body in setters:
        require(body.index("asResource()") < body.index("result = CJ_TLS_SetHostName")
                < body.index("if (result == 0)") < body.index("throw TlsException"), "hostname")
    source("tls", T+"certificate", "convertNativeChain convertNativeCertificate CertChainItem",
           "if (item.size > 0 && !item.buffer.isNull())", "item.size > maxDerSize",
           "if (!item.buffer.isNull() && item.size > 0)", "if (resultCount == 0)",
           "buffer[0..Int64(certificate.size)].clone()")
    old, size = z.Ints("maximum item_size")
    present = z.Bool("present")
    usable = z.And(size > 0, present)
    def preserves(maximum):
        return z.And(maximum >= old, z.Implies(usable, maximum >= size),
                     z.Implies(z.Not(usable), maximum == old))
    prove("chain buffer induction", [old >= 0, old < 2**31, size >= -(2**31), size < 2**31],
          preserves(z.If(z.And(usable, size > old), size, old)), preserves(z.If(usable, size, old)))
    for chain in product(((-1, True), (0, True), (1, False), (1, True), (3, True)), repeat=4):
        count = maximum = 0
        for width, valid in chain:
            if width > 0 and valid:
                maximum = max(maximum, width)
                count += 1
        buffer = bytearray(maximum)
        out = []
        for i, (width, valid) in enumerate(chain):
            if valid and width > 0:
                require(width <= len(buffer), chain)
                buffer[:width] = bytes([i])*width
                out.append(bytes(buffer[:width]))
        require(len(out) == count and (maximum == 0) == (count == 0) and
                out == [bytes([j])*w for j, (w, ok) in enumerate(chain) if ok and w > 0], chain)

    code = source("tls", T+"tls_signature", "SignatureType SignatureSchemeType sigalgsToByteArray",
                  "StringBuilder(sigalgs[0].toString())", "result.append(r':')",
                  "result.append(Rune(0))", "if (sigalgs.isEmpty())")
    for name, count in (("SignatureType", 3), ("SignatureSchemeType", 14)):
        section = code.split("enum "+name+" ")[1].split("public enum")[0]
        values = re.findall(r"(?m)^\s*\| (\w+)", section)
        labels = dict(re.findall(r'case (\w+) => "(\w+)"', section))
        equal = re.findall(r"case \((\w+), (\w+)\) => true", section)
        require(len(values) == count == len(set(labels.values())) and set(labels) == set(values)
                and equal == [(v, v) for v in values] and "case _ => false" in section, name)
        for words in product(labels.values(), repeat=3):
            wire = (words[0] + "".join(":" + w for w in words[1:]) + "\0").encode()
            require(wire.count(b"\0") == 1 and wire.endswith(b"\0") and
                    tuple(wire[:-1].decode().split(":")) == words, words)
    n, chars = z.Ints("tokens chars")
    prove("list terminator and separators", [n >= 1, chars >= n],
          chars + (n-1) + 1 == chars + n, chars + (n-1) == chars + n)


def dpor():
    source("dpor", U+"dpor_pop", "DporPopHb hbEdge adjacent dporGuideMatchesDecision exceedsSwitchBound",
           "(m + 63) / 64", "hbRows[tp][w] = hbRows[tp][w] | hbRows[b][w]",
           "hbRows[tp][w] & hbCols[tq][w]", "hbRows[ta][tb / 64] >> (tb % 64)",
           "case Keep => d.chosen < 0 && d.kind == Switch",
           "case Strand => d.chosen < 0 && d.kind != Switch", "case Grant(t) => d.chosen == t",
           "if (switchBound < 0)", "case Grant(_) => grants += 1", "return grants > switchBound")
    count, j = z.Ints("notable index")
    prove("DPOR word capacity", [0 <= j, j < count, count <= 2**63-64],
          z.And(j/64 < (count+63)/64, (j/64)*64 + j%64 == j), j/64 < count/64)
    chosen = z.Int("chosen")
    switch = z.Bool("switch")
    def choices(grant):
        return z.Sum([z.If(x, 1, 0) for x in (z.And(chosen < 0, switch),
                      z.And(chosen < 0, z.Not(switch)), grant)]) == 1
    prove("guide partition", [], choices(chosen >= 0), choices(chosen > 0))
    bound, grants = z.Ints("bound grants")
    prove("switch budget", [grants >= 0],
          z.Not(z.And(bound >= 0, grants > bound)) == z.Or(bound < 0, grants <= bound),
          z.Not(z.And(bound >= 0, grants >= bound)) == z.Or(bound < 0, grants <= bound))

    # All forward DAGs on five ordered notable vertices. Compare bitset closure
    # with a graph traversal, and row/column intersection with an intermediate vertex.
    nodes = range(5)
    possible = [(a, b) for a in nodes for b in nodes if a < b]
    for mask in range(1 << len(possible)):
        out = [[] for _ in nodes]
        for i, (a, b) in enumerate(possible):
            if mask >> i & 1:
                out[a].append(b)
        bits = [sum(1 << b for b in row) for row in out]
        for a in reversed(nodes):
            for b in out[a]:
                bits[a] |= bits[b]
        cols = [sum(1 << a for a in nodes if bits[a] >> b & 1) for b in nodes]
        reachable = []
        for a in nodes:
            work, seen = out[a].copy(), set()
            while work:
                b = work.pop()
                if b not in seen:
                    seen.add(b)
                    work.extend(out[b])
            reachable.append(seen)
            require(seen == {b for b in nodes if bits[a] >> b & 1}, (a, mask))
        for a, b in possible:
            has_middle = any(b in reachable[c] for c in reachable[a])
            require(bool(bits[a] & cols[b]) == has_middle, (a, b, mask))
    print("  DAG closure and adjacency: 1024 graphs")

    report = source("dpor", U+"dpor_report", "dporRecordWindowRaces DporReport",
                    "if (!raceSeen.contains(key))", "raceSeen.add(key, true)", "racePairs.add(lo)")
    template = match(r'let key = "([^"]+)"', report)
    require(template.split("|") == ["$"+"{lo."+x+"}" for x in
            ("actorA", "pcA", "actorB", "pcB", "addr", "size")], template)
    pairs = list(product((1, 12), repeat=6))
    require(len({"|".join(map(str, row)) for row in pairs}) == len(pairs), "race key")
    def record(seen, order):
        for i in range(3):
            if i in seen:
                yield "duplicate", (seen, order)
            else:
                yield "new", (seen | {i}, order+(i,))
    explore("race deduplication", (frozenset(), ()), record,
            lambda seen, order: set(order) == seen and len(seen) == len(order), "new duplicate")


def pct():
    source("pct", U+"pct_coordinator", "fairYieldLocked transferLocked abortIterationLocked",
           "table.markGated(me)", "if (to < 0)", "table.markRunning(me)", "transferLocked(to)",
           "table.markRunning(to)", "holder = to", "sched.resetStarvation()",
           "deadlocked = true", "holder = -1", "table.isWaiting(i) || table.isGated(i)", "wake(waved[w])")
    def schedule(holder, running, woken, aborted):
        if aborted:
            return
        gated = running - {holder}
        yield "resume", (holder, gated | {holder}, woken, False)
        for other in range(3):
            if other != holder:
                yield "transfer", (other, gated | {other}, woken, False)
        yield "abort", (-1, frozenset(), frozenset(range(3)) - {holder}, True)
    explore("three actor handoff", (0, frozenset({0}), frozenset(), False), schedule,
            lambda h, r, w, stopped: (h == -1 and not r and len(w) == 2) if stopped
            else r == {h} and not w, "resume transfer abort")
    me, other = z.Ints("holder target")
    running = z.BitVec("running", 3)
    def flag(actor):
        return z.If(actor == 0, z.BitVecVal(1, 3), z.If(actor == 1, z.BitVecVal(2, 3), z.BitVecVal(4, 3)))
    prove("single running actor", [0 <= me, me < 3, 0 <= other, other < 3, me != other, running == flag(me)],
          ((running & ~flag(me)) | flag(other)) == flag(other), (running | flag(other)) == flag(other))

    window = source("pct", U+"pct_window", "runWindowInternal runInitialActor",
           "if (activateRet != 0)", "var installed = false", "if (installRet != 0)", "installed = true",
           "if (installed)", "pctInstallCurrentIteration(None)", "coord.signalDrain()",
           "coord.childExit(None, Thread.currentThread.id)", "coord.awaitRegisteredActors(futures.size)")
    require(re.search(r"finally\s*\{\s*if \(installed\) \{\s*pctInstallCurrentIteration\(None\)", window),
            "clear only after installation")
    require(re.search(r"finally\s*\{\s*pctRoute.*coord.childExit.*\s+coord.signalDrain\(\)", window),
            "initial actor cleanup")
    # Compare two instances contending for one installation slot. Activation is
    # abstracted as a precondition. An unsuccessful install must leave the winner.
    def compete(phases, owner):
        for i, phase in enumerate(phases):
            def move(to):
                return phases[:i]+(to,)+phases[i+1:]
            if phase == "ready":
                if owner is None:
                    yield "acquire", (move("owned"), i)
                else:
                    yield "fail", (move("lost"), owner)
            elif phase == "owned":
                yield "finish", (move("done"), None)
                yield "exception", (move("done"), None)
            elif phase == "lost":
                yield "unwind", (move("done"), owner)
    explore("window installation", (("ready", "ready"), None), compete,
            lambda phases, owner: [i for i, p in enumerate(phases) if p == "owned"] ==
            ([] if owner is None else [owner]), "acquire fail finish exception unwind")
    installed, occupied = z.Bools("installed occupied")
    prove("cleanup preserves competing window", [z.Implies(installed, occupied)],
          z.If(installed, False, occupied) == z.And(occupied, z.Not(installed)),
          z.BoolVal(False) == z.And(occupied, z.Not(installed)))


def scenarios():
    source("scenarios", U+"scenario_engine", "ModeEngine DporEngine runIteration deliver",
           "runner.executeReset()", "return runner.failedIterationResult(iteration, e)",
           "ctx.results[previous] = ctx.results[previous].withoutArtifacts()",
           "if (!callback(ctx.results[i], i))", "ctx.results[last].withDporReport(explorationReport(ctx))")
    runner = source("scenarios", U+"scenario_runner", "failedIterationResult runValidationTail",
                    "var result = failed", "if (!executeVerify(state))", "if (!validated.isConsistent)",
                    "return (result, cons)", "exception: Some(e)", "actorResults: [setup]")
    result = source("scenarios", U+"scenario_result",
                    "isSuccess allSucceeded failureCount totalFailureCount report withoutArtifacts withDporReport",
                    "get() { this.exception.isNone() }", "if (failedAfter)", "if (!r.isSuccess)",
                    "count += iter.failureCount", "Total failures: $"+"{totalFailureCount}",
                    "dporReport: Some(report)")
    initial, verified, consistent, thrown = z.Bools("initial verify consistent thrown")
    failed = z.If(thrown, True, z.If(z.Not(consistent), True, z.If(z.Not(verified), True, initial)))
    prove("validation cannot erase failure", [], z.Not(failed) == z.And(
          z.Not(initial), verified, consistent, z.Not(thrown)),
          z.Not(z.If(verified, False, failed)) == z.And(z.Not(initial), verified, consistent, z.Not(thrown)))
    n, errors = z.Ints("actors failed_actors")
    after = z.Bool("failedAfter")
    failures = errors + z.If(after, 1, 0)
    prove("scenario totals", [0 <= errors, errors <= n],
          z.And(failures + (n-errors) == n+z.If(after, 1, 0),
                (failures == 0) == z.And(z.Not(after), errors == 0)),
          (failures == 0) == (errors == 0))
    for failed_after, invalid, actor_errors in product((False, True), (False, True), range(4)):
        all_succeeded = not (failed_after or actor_errors or invalid)
        if invalid and not failed_after:
            continue  # runValidationTail marks inconsistent iterations failed.
        require(all_succeeded == (int(failed_after)+actor_errors == 0), "verdict vs count")
    # The synthetic actor already carries the setup failure.
    setup = runner.split("func failedIterationResult")[1].split("func executeReset")[0]
    counter = result.split("prop failureCount:")[1].split("public class ScenarioResult")[0]
    require("exception: Some(e)" in setup and "actorResults: [setup]" in setup and
            'actorName: "iteration_setup"' in setup and "failedAfter: false" in setup, setup)
    require(re.search(r"if \(failedAfter\) \{\s*count \+= 1", counter)
            and re.search(r"if \(!r.isSuccess\) \{\s*count\+\+", counter), counter)
    prove("synthetic failure count", [n == 1, errors == 1, z.Not(after)], failures == 1, failures + 1 == 1)
    def append(records, stopped):
        if stopped or len(records) == 5:
            return
        old = records[:-1]+((False,) if records else ())
        for event in ("normal", "race", "failure", "setup"):
            yield event, (old+(event != "setup",), event != "normal")
    reached = explore("DPOR artifact retention", ((), False), append,
                      lambda records, stopped: not any(records[:-1]) and
                      (not records or stopped or records[-1]), "normal race failure setup")
    for records, _ in reached:
        for early in range(len(records)+1):
            delivered = []
            for i in range(len(records)):
                delivered.append((i, records[i], i == len(records)-1))
                if i == early:
                    break
            require(sum(r[2] for r in delivered) ==
                    int(bool(records) and early >= len(records)-1), delivered)


def json_tape():
    source("json_tape", "encoding/json/json_tape", "tapeKind tapeOffset",
           "(head >> 32) & 0xF", "TAPE_LOW_HALF: UInt64 = 0xFFFF_FFFF", "Int64(head & TAPE_LOW_HALF)")
    head = z.BitVec("head", 64)
    kind = z.ZeroExt(60, z.Extract(35, 32, head))
    offset = z.ZeroExt(32, z.Extract(31, 0, head))
    prove("tape field isolation", [],
          z.And((head >> 32) & 15 == kind, head & 0xffffffff == offset),
          (head >> 32) & 31 == kind)


MODELS = (json_tape, packages, path_setup, kits, pem, wrappers, der, x509, tls, dpor, pct, scenarios)


def build():
    paths, previous, summary = inventory()
    for model in MODELS:
        before = set(rows)
        print(f"[{model.__name__}]")
        model()
        added = set(rows) - before
        require(added and all(rows[p]["model"] == model.__name__ for p in added), model.__name__)
    gap = paths - previous
    require(gap == set(rows), {"missing": sorted(gap-set(rows)), "extra": sorted(set(rows)-gap)})
    require(len(gap) == 57 and len(paths) == 298, "production inventory changed")
    require(stats["rejected"] >= 10 and stats["machines"] >= 2, "insufficient controls or FSMs")
    return dict(suite=HERE.name, wave=28, repo=REPO, revision=REV, baseline=summary,
                production_files=len(paths), previously_anchored=len(previous),
                new_files=len(rows), anchors=[rows[p] for p in sorted(rows)])


def main():
    expected = json.loads(MANIFEST.read_text())
    actual = build()
    if expected["anchors"] != actual["anchors"]:
        saved = {item["file"]: item for item in expected["anchors"]}
        diff = [p for p in set(saved) | set(rows) if saved.get(p) != rows.get(p)]
        raise AssertionError(f"manifest or source drift, differing entries: {sorted(diff)}")
    n = sum(len(r["symbols"]) for r in rows.values())
    packages_only = sum(r["kind"] == "package" for r in rows.values())
    total = actual["production_files"]
    print(f"PASS {total}/{total} production files anchored, {len(rows)} new "
          f"({packages_only} package-only), {n}/{n} listed symbols verified")
    print(f"Z3 {z.get_version_string()}: {stats['proofs']} proofs, {stats['rejected']} controls rejected")
    print(f"{stats['machines']} FSMs, {stats['states']} reachable states, {stats['edges']} edges")


if __name__ == "__main__":
    main()

