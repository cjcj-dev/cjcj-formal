"""Read-only bindings to the reviewed Cangjie implementation."""

import ast
import hashlib
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT = "/root/cj_build/wt_010_stdx"
PIN = "653bf585dcad6b2ffefadc3166d8816c0b7ac142"
# SHA256 of ordered (relative path NUL file NUL) pairs at PIN.
REVIEWED = "022d4023c955f0ff593ae77959875c9fe50bc025768bc75a4c17f647f384ab19"


def options(parser):
    parser.add_argument(
        "--stdx",
        type=Path,
        default=os.getenv("STDX_ROOT") or DEFAULT,
        help="repository root, or its src/stdx directory",
    )
    return parser.parse_args()


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def capture(pattern, text):
    m = re.search(pattern, text)
    require(m, f"expected source expression {pattern!r}")
    return m[1]


def byte(literal):
    return ast.literal_eval(literal)[0]


def escape_map(code):
    pairs = re.findall(r"""escapeTable\[Int64\((b'.+?')\)\] = (b'.+?')""", code)
    return {byte(a): byte(b) for a, b in pairs}


def read_sources(root):
    root = root.resolve()
    if (root / "actors/mailbox.cj").is_file():
        root = root.parent.parent
    index = json.loads((HERE / "anchors.json").read_text())
    rows = index["anchors"]
    data = {}
    digest = hashlib.sha256()
    for row in rows:
        f = row["file"]
        require(
            row["repo"] == "cangjie-stdx"
            and row["model"] == "SpecStdxActorsSyntaxLog"
            and f.startswith("src/stdx/")
            and ".." not in Path(f).parts,
            f,
        )
        raw = (root / f).read_bytes()
        digest.update(f.encode() + b"\0" + raw + b"\0")
        body = raw.decode()
        code = re.sub(r"(?m)^\s*(?:/\*|\*|//).*", "", body)
        tokens = set(re.findall(r"\b\w+\b", code))
        missing = set(row["symbols"]) - tokens
        require(row["symbols"] and not missing, f"{f} missing {missing}")
        data[f[9:-3]] = body
    require(len(rows) == len(data) and data, "duplicate/empty anchor set")
    status = "exact match" if digest.hexdigest() == REVIEWED else "DRIFT, review model applicability"
    print(
        f"[anchors] {len(rows)} files, {sum(len(r['symbols']) for r in rows)} symbols, "
        f"{PIN[:8]} {status} in {root}"
    )
    return data


def tables(src):
    b64 = src["encoding/base64/base64_string"]
    hx = src["encoding/hex/hex_string"]
    result = {}
    for kind, code in [("base64", b64), ("hex", hx)]:
        lut = [255] * 256
        ranges = re.findall(
            r"for \(b in Int64\(b'(.)'\)\.\.=Int64\(b'(.)'\)\) \{\s*"
            r"table\[b\] = UInt8\(b - Int64\(b'(.)'\)(?: \+ (\d+))?\)",
            code,
        )
        require(len(ranges) == 3, "decode ranges")
        for first, last, bias, plus in ranges:
            for i in range(ord(first), ord(last) + 1):
                lut[i] = i - ord(bias) + int(plus or 0)
        for key, val in re.findall(r"table\[Int64\((b'.+?')\)\] = (\d+u8|HEX_WHITESPACE)", code):
            lut[byte(key)] = 254 if val == "HEX_WHITESPACE" else int(val[:-2])
        alphabet = capture(r'ENCODE_CHARS\w* = "([^"]+)"', code).encode()
        result[kind] = alphabet, lut
    return result
