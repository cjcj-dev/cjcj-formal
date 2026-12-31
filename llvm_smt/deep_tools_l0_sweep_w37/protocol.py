import re

import z3 as z
from z3 import And, Bools, If, Implies, Ints, Not, Or

from vc import byte, lower, src

server = src("lsp/server/src/main")
docs = src("lsp/protocol/src/Documents")
rename = src("lsp/server/src/Rename")
completion = src("lsp/src/Completion")
query = src("lsp/server/src/Completion")


def protocol():
    i, n, a, b, c, u, w, q, p = Ints("i n a b c units width query path")
    x, y, t = Bools("x y t")
    live = And(i >= 0, i < n, n < 2**63)
    s = server("filePath").need(
        'if (!uri.startsWith("file:///"))', "var idx: Int64 = 7", "if (bytes[idx] == 37)", "idx += 3"
    )
    initial = int(s.find(r"idx: Int64 = (\d+)")[1])
    prefix = s.find(r'uri.startsWith\("([^"]+)"\)')[1]
    s.check(
        "uri_local_slash",
        n >= len(prefix),
        n - initial,
        n - initial - 1,
        lambda left: And(left >= 1, n - left == len("file://")),
        "file URI decoder preserves absolute root slash",
        "skip third slash",
    )
    bad = s.guard("idx + 2 >= bytes.size", {"idx": i, "bytes.size": n})
    s.branch(
        "uri_escape_bounds",
        bad,
        live,
        lambda reject: Implies(Not(reject), And(i + 1 < n, i + 2 < n, i + 3 <= n)),
        "percent escape has two following bytes",
        i + 2 > n,
        "allow equality at EOF",
    )
    reserved = s.guard("bytes[idx] == 35 || bytes[idx] == 63", {"bytes[idx]": c})
    s.branch(
        "uri_reserved",
        reserved,
        byte(c),
        lambda reject: Implies(Not(reject), And(c != ord("#"), c != ord("?"))),
        "literal fragment and query separators rejected",
        c == 35,
        "allow raw query",
    )
    s = server("hex")
    ranges = re.findall(r"if \((.*?)\) \{ return byte - (\d+) \}", s.body)

    def decode(c, corrupt=False):
        v = z.IntVal(-1)
        for guard, base in reversed(ranges):
            v = If(lower(guard, {"byte": c}), c - int(base) + (1 if corrupt and base == "87" else 0), v)
        return v

    s.check(
        "uri_hex_cases",
        byte(c),
        decode(c),
        decode(c, True),
        lambda digit: And(
            (digit >= 0) == Or(And(c >= 48, c < 58), And(c >= 65, c < 71), And(c >= 97, c < 103)),
            digit < 16,
            Implies(digit >= 0, digit == If(c <= 57, c - 48, c % 32 + 9)),
        ),
        "ASCII hex both cases map to a nibble and others throw",
        "shift lowercase alphabet",
    )
    s = server("fileUri")
    high = s.expr("byte / 16", {"byte": c})
    low = s.expr("byte % 16", {"byte": c})
    s.need("0123456789ABCDEF", "digits[Int64(byte / 16)]", "digits[Int64(byte % 16)]")
    s.check(
        "uri_roundtrip",
        byte(c),
        (high, low),
        (low, high),
        lambda h, l: And(h >= 0, h < 16, l >= 0, l < 16, 16 * h + l == c),
        "hex lookup in bounds and byte round-trips",
        "swap nibbles",
    )
    s = server("nativeFilePath", 87)
    short = s.expr("bytes.size < 4", {"bytes.size": n})
    s.branch(
        "uri_windows_drive",
        short,
        n >= 0,
        lambda reject: Implies(Not(reject), And(n > 1, n > 2, n > 3)),
        "drive letter colon and slash reads guarded",
        n < 3,
        "allow three bytes",
    )
    s = docs("ProtocolPosition.init")
    bad = s.guard("line < 0 || character < 0", {"line": a, "character": b})
    s.branch(
        "lsp_negative",
        bad,
        True,
        lambda reject: Not(reject) == And(a >= 0, b >= 0),
        "positions admit zero and reject either negative component",
    )
    s = docs("ProtocolOffset")
    lf = s.guard(
        "offset < bytes.size && bytes[offset] == 10", {"offset": i + 1, "bytes.size": n, "bytes[offset]": c}
    )
    s.check(
        "lsp_crlf",
        live,
        If(lf, i + 2, i + 1),
        If(c == 10, i + 2, i + 1),
        lambda j: And(j > i, j <= n, (j == i + 2) == And(n - i >= 2, c == 10)),
        "CR consumes a following LF only when present",
        "remove lookahead bound",
    )
    s.need("if (line < position.line) { return bytes.size }")
    g = s.guard("line < position.line", {"line": a, "position.line": b})
    s.check(
        "lsp_missing_line",
        And(a >= 0, a < b, n > 0),
        If(g, n, 0),
        If(g, n - 1, 0),
        lambda end: end == n,
        "line past last clamps to byte EOF",
        "clamp to last byte",
    )
    cmp, wide, narrow = s.find(
        r"UInt32\(decoded\[0\]\) > (0x\w+?)u32\) \{ (\d+) \} else \{ (\d+) \}"
    ).groups()
    width = If(c > int(cmp, 16), int(wide), int(narrow))
    scalar = And(c >= 0, c <= 0x10FFFF, Or(c < 0xD800, c > 0xDFFF))
    s.check(
        "lsp_scalar_units",
        scalar,
        width,
        If(c >= 65535, 2, 1),
        lambda size: And(size >= 1, size <= 2, (size == 2) == (c >= 65536)),
        "only supplementary scalars use two UTF-16 units",
        "misclassify U+FFFF",
    )
    split = s.guard(
        "units + width > position.character", {"units": u, "width": width, "position.character": q}
    )
    s.branch(
        "lsp_split_surrogate",
        split,
        And(scalar, u >= 0, u < q),
        lambda err: err == And(c >= 65536, q - u == 1),
        "only interior surrogate offset throws",
        u + width >= q,
        "reject complete scalar",
    )
    s = docs("ProtocolPositionAt")
    bad = s.guard("byteOffset < 0 || byteOffset > bytes.size", {"byteOffset": q, "bytes.size": n})
    s.branch(
        "lsp_byte_domain",
        bad,
        n >= 0,
        lambda err: Not(err) == And(q >= 0, n - q >= 0),
        "inverse mapping admits both endpoints",
        Or(q < 0, q >= n),
        "reject EOF",
    )
    split = s.guard("offset + decoded[1] > byteOffset", {"offset": i, "decoded[1]": w, "byteOffset": q})
    s.branch(
        "lsp_utf8_boundary",
        split,
        And(live, i < q, q <= n, w >= 1, w <= 4, i + w <= n),
        lambda reject: Implies(Not(reject), And(i + w > i, i + w <= q)),
        "successful inverse step never crosses requested byte",
        i + w > q + 1,
        "allow one-byte overshoot",
    )
    between = s.guard("offset == byteOffset", {"offset": i + 1, "byteOffset": q})
    s.branch(
        "lsp_crlf_middle",
        between,
        And(i >= 0, i < q, i + 1 < n),
        lambda err: Implies(Not(err), i + 2 <= q),
        "inverse offset cannot split CRLF",
    )
    s = docs("DocumentStore.Change").need(
        "version <= previous.version",
        "if (begin > end)",
        "text[0..begin] + change.text + text[end..text.size]",
        "return Open(uri, version, text)",
    )
    stale = s.guard("version <= previous.version", {"version": a, "previous.version": b})
    s.branch(
        "lsp_version",
        stale,
        True,
        lambda reject: Not(reject) == (a - b >= 1),
        "successful publication strictly increases version",
        a < b,
        "allow repeated version",
    )
    reversed_ = s.guard("begin > end", {"begin": a, "end": b})
    s.check(
        "lsp_change_size",
        And(a >= 0, a <= n, b >= 0, b <= n, w >= 0, Not(reversed_)),
        a + w + n - b,
        a + w + n - a,
        lambda size: And(size >= w, size - w == n - (b - a)),
        "splice conserves bytes outside selected range",
        "retain removed segment",
    )
    s = rename("RenameTransaction.init")
    hit = s.guard(
        "found.path == path && position.line == found.start.line && position.line == found.end.line && position.character >= found.start.character && position.character < found.end.character",
        {
            "found.path == path": x,
            "position.line == found.start.line": y,
            "position.line == found.end.line": t,
            "position.character": q,
            "found.start.character": a,
            "found.end.character": b,
        },
    )
    s.branch(
        "rename_half_open",
        hit,
        True,
        lambda selected: If(And(x, y, t), selected == And(q - a >= 0, b - q >= 1), Not(selected)),
        "same file and line with end-exclusive character hit",
        And(x, y, t, q >= a, q <= b),
        "close upper endpoint",
    )
    bad = s.guard(
        "!target.canRename || target.declaration.isNone() || !sources.contains(target.declaration.getOrThrow().path)",
        {
            "target.canRename": x,
            "target.declaration.isNone()": Not(y),
            "sources.contains(target.declaration.getOrThrow().path)": t,
        },
    )
    s.branch(
        "rename_editable",
        bad,
        True,
        lambda err: Implies(Not(err), And(x, y, t)),
        "editable declaration must be available in snapshot",
        Or(Not(x), Not(y)),
        "omit source check",
    )
    s.need("if (text[begin..end] != target.name) { continue }", "if (seen.add(key)) { edits.add(")
    g = s.guard("text[begin..end] != target.name", {"text[begin..end] != target.name": Not(x)})
    fresh = s.guard("seen.add(key)", {"seen.add(key)": Not(y)})
    s.branch(
        "rename_filter",
        And(Not(g), fresh),
        True,
        lambda edit: Implies(edit, And(x, Not(y))),
        "skip aliases and duplicate path-start keys",
        fresh,
        "ignore spelling",
    )
    s = rename("RenameTransaction.offsetAfter")
    g = s.expr(
        "edit.path == path && edit.last <= offset", {"edit.path == path": x, "edit.last": b, "offset": i}
    )
    delta = s.expr(
        "edit.text.size - (edit.last - edit.first)", {"edit.text.size": w, "edit.last": b, "edit.first": a}
    )
    s.check(
        "rename_offset",
        And(a >= 0, b >= a, w >= 0, i >= 0),
        If(g, i + delta, i),
        If(And(x, b < i), i + delta, i),
        lambda j: If(Or(Not(x), i < b), j == i, And(j >= a, j - a - w == i - b)),
        "preceding replacement preserves distance from edit end",
        "exclude adjacent edit",
    )
    s = rename("RenameTransaction.changed")
    g = s.expr(
        "edit.path == snapshot.uri && edit.first < limit",
        {"edit.path == snapshot.uri": x, "edit.first": a, "limit": b},
    )
    s.need("limit = edit.first")
    s.branch(
        "rename_descending",
        g,
        And(a >= 0, b >= 0),
        lambda chosen: Implies(chosen, And(x, b - a >= 1)),
        "candidate iteration strictly lowers limit",
        And(x, a <= b),
        "allow reselection",
    )
    s = rename("RenameTransaction.result")
    g = s.guard(
        "sources.contains(snapshot.uri) && (sources[snapshot.uri].version != snapshot.version || sources[snapshot.uri].text != snapshot.text)",
        {
            "sources.contains(snapshot.uri)": x,
            "sources[snapshot.uri].version != snapshot.version": y,
            "sources[snapshot.uri].text != snapshot.text": t,
        },
    )
    s.branch(
        "rename_freshness",
        g,
        x,
        lambda changed: Implies(Not(changed), And(Not(y), Not(t))),
        "publication checks both version and text of open document",
        y,
        "compare version alone",
    )
    s = completion("CompletionSpan.identifierBounds")
    g = s.guard(
        "token.kind == TokenKind.RPAREN && !calls.isEmpty()",
        {"token.kind == TokenKind.RPAREN": x, "calls.isEmpty()": n == 0},
    )
    s.branch(
        "complete_pop",
        g,
        n >= 0,
        lambda pop: Implies(pop, And(x, n - 1 >= 0)),
        "closing parenthesis cannot pop empty stack",
        x,
        "unconditional pop on close",
    )
    bad = s.guard("right > text.size || right < left", {"right": b, "text.size": n, "left": a})
    inside = s.guard("left <= offset && offset <= right", {"left": a, "offset": q, "right": b})
    s.branch(
        "complete_interpolation",
        And(Not(bad), inside),
        a >= 0,
        lambda recurse: Implies(recurse, And(a <= b, b <= n, q - a >= 0, q - a <= b - a)),
        "recursive completion cursor relative to bounded interpolation",
        inside,
        "omit text extent guard",
    )
    g = s.guard(
        "begin <= offset && offset < begin + comment.Length()",
        {"begin": a, "offset": q, "comment.Length()": w},
    )
    s.branch(
        "complete_comment",
        g,
        w >= 0,
        lambda reject: reject == And(q - a >= 0, q - a < w),
        "half-open comment exclusion leaves following cursor available",
        And(a <= q, q <= a + w),
        "include comment end",
    )
    s = completion("CompletionSpan.byteOffset")
    bad = s.guard("line < 1 || line > lines.size || column < 1", {"line": a, "lines.size": n, "column": b})
    s.branch(
        "complete_line_table",
        bad,
        n >= 0,
        lambda err: Implies(Not(err), And(a - 1 >= 0, a - 1 < n, b - 1 >= 0)),
        "conversion to zero-based line and column cannot underflow",
        Or(a < 0, a > n, b < 1),
        "accept line zero",
    )
    s = query("qualifiedTokenAt")
    g = s.guard(
        "probe > 0 && isIdentByte(bytes[probe - 1])", {"probe": i, "isIdentByte(bytes[probe - 1])": x}
    )
    s.branch(
        "complete_previous",
        g,
        And(i >= 0, i <= n),
        lambda fallback: Implies(fallback, And(i - 1 >= 0, i - 1 < n)),
        "EOF fallback uses a live previous byte",
        x,
        "read before buffer",
    )
    g = s.guard("ws >= 2 && bytes[ws - 2] == 63", {"ws": i, "bytes[ws - 2] == 63": x})
    s.branch(
        "complete_optional_chain",
        g,
        live,
        lambda take: Implies(take, i - 2 >= 0),
        "optional chain separator consumes two available bytes",
        And(i >= 1, x),
        "accept one-byte prefix",
    )
    s = src("lsp/protocol/src/Framing")("MessageFramer.FeedChunk")
    g = s.guard("bytes.size <= discardRemaining", {"bytes.size": n, "discardRemaining": i})
    s.need("discardRemaining -= bytes.size", "bytes[offset..bytes.size]")
    s.check(
        "lsp_discard",
        And(i > 0, n > 0),
        (If(g, i - n, 0), If(g, 0, n - i)),
        (If(g, i - n, 0), If(g, 0, n)),
        lambda left, kept: And(left >= 0, kept >= 0, left - kept == i - n, Or(left == 0, kept == 0)),
        "fragment discard accounts for every incoming byte",
        "retain discarded prefix",
    )
