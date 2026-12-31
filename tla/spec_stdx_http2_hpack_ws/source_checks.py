"""Read-only source bindings. No Cangjie execution or automatic translation."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from string import ascii_letters, digits

HERE = Path(__file__).resolve().parent
DEFAULT = "/root/cj_build/wt_010_stdx"
PIN = "e03488a9c40d547486c34996e0e6691405432d7d"
PREFIX = "src/stdx/net/http/"
ALNUM = ascii_letters + digits
TOKEN = ALNUM + "!#$%&'*+-.^_`|~"
BCHARS = ALNUM + "'()+_,-./:=?"


def options():
    p = argparse.ArgumentParser()
    p.add_argument("--stdx", type=Path, default=Path(os.getenv("STDX_ROOT", DEFAULT)))
    p.add_argument("--revision", help="Git commit to read, or WORKTREE for local files")
    return p.parse_args()


def sources(opts):
    root = opts.stdx.resolve(strict=True)
    anchors = json.loads((HERE / "anchors.json").read_text())["anchors"]

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "--no-lazy-fetch", "-C", str(root), *args], text=True
        ).strip()

    rev = opts.revision or (PIN if root == Path(DEFAULT) else "WORKTREE")
    work = {Path(a["file"]).stem: (root / a["file"]).read_text() for a in anchors}
    if rev == "WORKTREE":
        print(f"[source] {root} WORKTREE")
        files = work
    else:
        commit = git("rev-parse", "--verify", "--end-of-options", rev + "^{commit}")
        files = {k: git("show", f"{commit}:{PREFIX}{k}.cj") for k in work}
        delta = [k for k in work if work[k].strip() != files[k]]
        print(
            f"[source] {root} HEAD={git('rev-parse', 'HEAD')[:8]} checked={commit[:12]}"
            f" differing files={delta}"
        )
    for a in anchors:
        name = Path(a["file"]).stem
        if a["repo"] != "cangjie-stdx" or a["file"] != PREFIX + name + ".cj":
            raise ValueError(a)
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", files[name], flags=re.S)
        for symbol in a["symbols"]:
            if not re.search(r"\b" + re.escape(symbol) + r"\b", code):
                raise ValueError(f"missing {name}.cj::{symbol}")
    print(f"[anchors] {len(files)} files, {sum(len(a['symbols']) for a in anchors)} exact names")
    return files


def required(src, pattern):
    match = re.search(pattern, src, re.M)
    if not match:
        raise ValueError(f"source binding needs review: {pattern}")
    return match


def codebook(files):
    text = files["hpack_quick_huffman"]
    rows = re.findall(r"^\s*addChar\(root, (\d+), (0x[0-9a-f]+), (\d+)\)", text, re.M)
    if [int(i) for i, c, n in rows] != list(range(256)):
        raise ValueError("unexpected QuickHuffman.buildTrie layout")
    eos = int(required(text, r"EOS_LSB: UInt64 = (0x[\da-f_]+)").group(1), 16)
    bits = int(required(text, r"EOS_LEN: UInt64 = (\d+)").group(1))
    return [(int(c, 16), int(n)) for i, c, n in rows] + [(eos, bits)]


def token_chars(files):
    src = files["str"]
    required(src, r"b.isAsciiNumberOrLetter\(\)")
    result = set(ALNUM)
    for case in re.findall(
        r"case (b'.*?) =>\s*(?:flags \|= CHAR_TOKEN|FIELD_VALUE \| FIELD_TOKEN)", src
    ):
        for ch in re.findall(r"b'(\\'|.)'", case):
            result.add(ch[-1])
    return result


def check_bindings(files):
    # Validate concrete guard/update sites used by the hand-written models.
    sites = {
        "constants": ["MAX_WINDOW: UInt32 = UInt32(2 ** 31 - 1)", "DEFAULT_WINDOW_SIZE = 65535u32"],
        "frame": [
            "this.increment = readUInt32(payloadWrapper.data[..4]) & 0x7FFFFFFF",
            "if (ack && payloadLen != 0)",
            "if (payloadLen64 % 6 != 0)",
            "if (this.increment == 0 || increment > MAX_WINDOW)",
        ],
        "http_server2_0": [
            "localWindow.fetchSub(len)",
            "if (cf.streamId != streamId)",
            "remoteWindow.fetchSub(frame.payloadLen)",
            "if (remoteWindow.load() > MAX_WINDOW)",
        ],
        "stream_server2_0": [
            "localWindow.fetchSub(frame.payloadLen)",
            "case HalfClosedLocal =>",
            "case HalfClosedRemote =>",
            "case ReservedLocal =>",
            "status = Closed",
        ],
        "hpack_header_table": [
            "if (incrSize > maxSize)",
            "reduceSizeTo(0)",
            "reduceSizeTo(maxSize - incrSize)",
            "while (size > limit && evictedCnt < insertedCnt)",
            "evictedCnt = evictedOrder + 1",
        ],
        "hpack_encoder": [
            "if (newMaxSize < pendingMinTableSize)",
            "if (minSize < targetSize)",
            "writeInt(minSize, 0x20u8, 5)",
            "writeInt(targetSize, 0x20u8, 5)",
            "if (value < maskN)",
            "while (v >= 128)",
            "v >>= 7",
            "UInt8(v & 0x7F)",
        ],
        "hpack_decoder": [
            "if (bufferLen > 7)",
            "if (bitsLen > bufferLen)",
            "value += part << shift",
            "part > ((Int64.Max - value) >> shift)",
            "shift += 7",
            "if ((t & 0x80) == 0)",
        ],
        "websocket": [
            "if (frame.payloadLength > 125)",
            "if (!frame.fin)",
            "if (payload.size == 1)",
            "if (!fragmentInProgress)",
            "if (fragmentInProgress)",
            "if (length < 65536)",
            "if (length < 126)",
            "if (frame.rsv1 || frame.rsv2 || frame.rsv3)",
        ],
        "cookie_jar": [
            'setCookieString.trimAscii().split(";", 2)',
            'nameAndValue.split("=", 2)',
            "if (!isCookieNameValid(name))",
            "if (!isCookieValueValid(value))",
        ],
        "cookie": ["value.size >= 2", "value[1..value.size - 1]", "return isTokenString(name)"],
    }
    for file in ("http_client2_0", "http_server2_0"):
        sites[file] = sites.get(file, []) + [
            "for ((k, v) in frame.orderedSettings)",
            "stream.remoteWindow.fetchAdd(increment)",
            "Int64(initialWindow) - Int64(this.remoteSettings[SettingsInitialWindowSize.code])",
        ]
    for file, snippets in sites.items():
        for line in snippets:
            if line not in files[file]:
                raise ValueError(f"review changed binding in {file}.cj: {line}")
    print(f"[bindings] {sum(map(len, sites.values()))} source expressions checked")


def findings(files):
    count = 0

    def report(kind, file, fragment, detail):
        nonlocal count
        src = files[file]
        if src.count(fragment) != 1:
            raise ValueError(f"ambiguous location: {fragment}")
        line = src[: src.index(fragment)].count("\n") + 1
        print(f"[FIND-{kind}] {PREFIX}{file}.cj:{line} {detail}")
        count += 1

    frame = files["frame"]
    for pattern, direction, category in (
        (r"case PriorityUpdate => (\w+)", "value()", "UNSOUND"),
        (r"case (\w+) => PriorityUpdate\b", "matchType()", "FP"),
    ):
        match = required(frame, pattern)
        code = int(match[1], 0)
        if code != 0x10:
            report(
                category,
                "frame",
                match[0],
                f"{direction} maps PRIORITY_UPDATE to {code:#04x}, expected 0x10 (RFC 9218 §7.1)",
            )
    # Check error classification, independent of the chosen error scope.
    # Padding length errors are separate and are not included in this check.
    for match in re.finditer(
        r"if \((payloadLen(?:64)? (?:>|<|!=) (?:Int64\(maxFrameSize\)|[458]))\) \{\s*"
        r'(throw HttpConnectionException\((\w+), "([^"]+)")',
        frame,
    ):
        if match[3] != "FrameSizeError":
            label = match[4].split(" payload")[0]
            report(
                "UNSOUND",
                "frame",
                match[2],
                f"{label} {match[1]} raises {match[3]} instead of FrameSizeError (RFC 9113 §4.2)",
            )

    # Valid padded PUSH_PROMISE with zero padding and promised stream 2.
    # Follow the concrete byte range as readUInt32 does (big-endian).
    push = frame.split("class PushFrame", 1)[1].split("class PingFrame", 1)[0]
    match = re.search(r"promisedId = readUInt32\(payload\[(\d+)\.\.(\d+)\]\)", push)
    if match and "padLen = payload[0]" in push and "if (!checkStreamId(promisedId))" in push:
        payload = bytes([0]) + (2).to_bytes(4, "big")
        observed = int.from_bytes(payload[int(match[1]) : int(match[2])], "big")
        if observed != 2:
            report(
                "FP" if not observed else "UNSOUND",
                "frame",
                match[0],
                f"PADDED PUSH_PROMISE reads stream {observed} instead of 2 with pad length 0"
                " (RFC 9113 §6.6)",
            )
    dep = "this.streamDependency = readUInt32(payload[start..4])"
    if dep in frame and "let start = if (padded)" in frame:
        report(
            "UNSOUND",
            "frame",
            dep,
            "padded HEADERS reads only three dependency bytes, e.g. 256 becomes 1 (RFC 9113 §6.2)",
        )

    # Replay the FileHandler selection and checkBoundary byte classes for
    # ordinary multipart Content-Type variants. Expected values are decoded.
    h, u = files["http_handler"], files["utils"]
    check = u.split("func checkBoundary(", 1)[1].split("\n}", 1)[0]
    chars = set(ALNUM)
    case = required(check, r"case (.+) => continue")[0]
    chars.update(c[-1] for c in re.findall(r"'(\\'|.)'", case))
    required(check, r"boundary.size < 1 \|\| boundary.size > 70")
    required(check, r'boundary.endsWith\(" "\)')
    if chars - {" "} != set(BCHARS):
        raise ValueError("unexpected boundary punctuation")
    if " " not in chars and "== b' '" not in check:
        report(
            "FP",
            "utils",
            case,
            "checkBoundary rejects decoded 'a b' with an interior space (RFC 2046 §5.1.1)",
        )
    prefix = 'v.startsWith("multipart/form-data")'
    split = 'let boundary = v.split("=")[1]'
    if prefix in h and split in h and "if (!checkBoundary(boundary))" in h:
        typ = "multipart/form-data"
        for header, expected, site in (
            ("Multipart/Form-Data; boundary=abc", "abc", prefix),
            (typ + '; boundary="abc"', "abc", split),
            (typ + "; name=abc", None, split),
            (typ + "-extra; boundary=abc", None, prefix),
        ):
            value = header.split("=")[1]
            got = (
                value
                if (
                    header.startswith(typ)
                    and 1 <= len(value) <= 70
                    and not value.endswith(" ")
                    and set(value) <= chars
                )
                else None
            )
            if got != expected:
                report(
                    "FP" if got is None else "UNSOUND",
                    "http_handler",
                    site,
                    f"{header!r} selects {got!r}, expected {expected!r} (RFC 7578 §4.1, RFC 9110 §8.3.1)",
                )
    first = "if (firstLine != reader.startBoundary)"
    if "let firstLine = reader.readLine()" in h and first in h:
        report(
            "FP",
            "http_handler",
            first,
            "requires the opening delimiter on line one with no transport padding (RFC 2046 §5.1.1)",
        )
    suffix = "if (!boundaryEnd && (a != CR || b != LF))"
    if suffix in h and "checkBoundaryEnd(buffer[" in h:
        report(
            "FP",
            "http_handler",
            suffix,
            "rejects transport padding before CRLF on a part delimiter (RFC 2046 §5.1.1)",
        )
    return count
