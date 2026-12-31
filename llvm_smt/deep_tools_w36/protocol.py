"""Document coordinates, splices, semantic links and diagnostic projection."""

import operator
from z3 import (
    And,
    Array,
    Bool,
    Bools,
    Contains,
    If,
    Int,
    IntSort,
    IntVal,
    Ints,
    Not,
    Or,
    Store,
    String,
    StringVal,
)
from vcgen import Source, count, in_range

DOC = "lsp/protocol/src/Documents"
SEM = "lsp/src/Semantics"
MAIN = "lsp/server/src/main"
fwd = Source(DOC, "ProtocolOffset")
inv = Source(DOC, "ProtocolPositionAt")
fwd.need(
    "if (line < position.line) { return bytes.size }",
    "if (units == position.character) { return offset }",
    "Rune.fromUtf8(bytes, offset)",
    "units += width",
    "offset += decoded[1]",
    "return offset",
)
inv.need(
    "while (offset < byteOffset)",
    "offset == byteOffset",
    "line++; units = 0",
    "Rune.fromUtf8(bytes, offset)",
    "offset += decoded[1]",
    "units += if",
    "return ProtocolPosition(line, units)",
)
cp = Int("scalar")


def scalar(x):
    return And(in_range(x, 0, 0x10FFFF), Not(in_range(x, 0xD800, 0xDFFF)), x != 10, x != 13)


def utf8(x):
    return If(x < 128, 1, If(x < 2048, 2, If(x < 65536, 3, 4)))


def units(s, x, mut=None):
    op, lim, wide, narrow = s.capture(
        r"UInt32\(decoded\[0\]\) ([><]=?) (0x\w+?)u32\) \{ (\d+) \} else \{ (\d+) \}"
    )
    cmp = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}[op]
    return If(
        cmp(x, int(lim, 16) if mut != "threshold" else 65536),
        1 if mut == "short" else int(wide),
        int(narrow),
    )


w = units(fwd, cp)
byte = utf8(cp)
fwd.v(
    "utf_scalar_width_relation",
    [scalar(cp)],
    w,
    units(fwd, cp, "short"),
    If(byte == 4, 2, 1),
    "count supplementary as one",
)
inv.v(
    "utf_first_supplementary",
    [scalar(cp), cp >= 65536],
    units(inv, cp),
    units(inv, cp, "threshold"),
    2,
    "strictly above 0x10000",
)
off, col, limit, target, line = Ints("offset column limit target line")
reject = inv.expr("byteOffset < 0 || byteOffset > bytes.size", {"byteOffset": off, "bytes.size": limit})
reject.case("utf_document_end_valid", [limit >= 0, off == limit], False, ">", ">=")
reject.case("utf_negative_invalid", [limit >= 0, off < 0], True, "||", "&&")
split = fwd.expr(
    "units + width > position.character", {"units": col, "width": w, "position.character": target}
)
split.case(
    "utf_surrogate_interior", [scalar(cp), col >= 0, target > col, target < col + w], True, "width", "1"
)
split.case("utf_boundary_after_rune", [scalar(cp), col >= 0, target == col + w], False, ">", ">=")
split8 = inv.expr(
    "offset + decoded[1] > byteOffset", {"offset": off, "decoded[1]": byte, "byteOffset": target}
)
split8.case(
    "utf_continuation_rejected",
    [scalar(cp), off >= 0, off < target, target < off + byte],
    True,
    "decoded[1]",
    "1",
)
split8.case("utf_final_byte_accepted", [scalar(cp), off >= 0, target == off + byte], False, ">", ">=")
cross = inv.expr("offset == byteOffset", {"offset": off + 1, "byteOffset": target})
cross.case("utf_crlf_gap_rejected", [off >= 0, target == off + 1], True, "==", "<")
nextByte = Int("nextByte")
crlf = fwd.expr(
    "offset < bytes.size && bytes[offset] == 10",
    {"offset": off + 1, "bytes.size": limit, "bytes[offset]": nextByte},
)
crlf.case("utf_lone_cr_at_eof", [limit == off + 1], False, "<", "<=")
crlf.case("utf_crlf_consumed_once", [limit > off + 1, nextByte == 10], True, "10", "13")
stop = fwd.expr(
    "offset < bytes.size && bytes[offset] != 10 && bytes[offset] != 13",
    {"offset": off, "bytes.size": limit, "bytes[offset]": nextByte},
)
stop.case("utf_column_stops_before_cr", [off < limit, nextByte == 13], False, "13", "10")

# One line of four symbolic scalars. Prefixes describe the loop invariant
# after each complete decode. -1 is the exception outcome.
runes = Ints("cp0 cp1 cp2 cp3")
domain = [scalar(x) for x in runes]


def prefixes(steps):
    xs = [IntVal(0)]
    for x in steps:
        xs.append(xs[-1] + x)
    return xs


byteAt = prefixes(map(utf8, runes))
colAt = prefixes(units(inv, x) for x in runes)


def offsetAt(t, mut=None):
    cols = prefixes(units(fwd, x, mut) for x in runes)
    offsets = byteAt if mut != "byte" else prefixes([1] * 4)
    out = offsets[-1]
    for i in reversed(range(4)):
        interior = split(
            updates={"units": cols[i], "width": cols[i + 1] - cols[i], "position.character": t}
        )
        out = If(t == cols[i], offsets[i], If(interior, -1, out))
    return out


def positionAt(t, mut=None):
    cols = prefixes(units(inv, x, mut) for x in runes)
    out = cols[-1]
    for i in reversed(range(4)):
        interior = split8(updates={"offset": byteAt[i], "decoded[1]": utf8(runes[i]), "byteOffset": t})
        out = If(t <= byteAt[i], cols[i], If(interior, -1, out))
    return out


def boundary(t, xs):
    return Or([t == x for x in xs])


fwd.v(
    "utf_byte_position_byte",
    domain + [boundary(target, byteAt)],
    offsetAt(positionAt(target)),
    offsetAt(positionAt(target), "byte"),
    target,
    "advance one byte per rune",
)
inv.v(
    "utf_position_byte_position",
    domain + [boundary(col, colAt)],
    positionAt(offsetAt(col)),
    positionAt(offsetAt(col), "short"),
    col,
    "inverse loses surrogate unit",
)
fwd.v(
    "utf_positions_injective",
    domain + [boundary(col, colAt), boundary(target, colAt), col < target],
    offsetAt(col) < offsetAt(target),
    offsetAt(col, "short") < offsetAt(target, "short"),
    True,
    "count every rune once",
)
inv.v(
    "utf_boundary_set_exact",
    domain + [in_range(target, 0, byteAt[-1])],
    positionAt(target) >= 0,
    positionAt(target) >= -1,
    boundary(target, byteAt),
    "accept split as a valid position",
)
fwd.v(
    "utf_column_clamp",
    domain + [col >= colAt[-1]],
    offsetAt(col),
    offsetAt(col, "byte"),
    byteAt[-1],
    "clamp at rune count",
)
fwd.discrepancy(
    "clamped_positions",
    50,
    "return offset",
    domain + [r == 97 for r in runes] + [col == 5, target == 6, offsetAt(col) == offsetAt(target)],
    dict(col1=col, col2=target, offset=offsetAt(col)),
)

s = Source(DOC, "DocumentStore.Change")
s.need(
    "version <= previous.version",
    "var text = previous.text",
    "for (change in changes)",
    "ProtocolOffset(text, range[0])",
    "ProtocolOffset(text, range[1])",
    "if (begin > end)",
    "else { text = change.text }",
    "return Open(uri, version, text)",
)
a, b, n, m, j = Ints("begin end length insertLength j")
older, newer = Ints("oldVersion newVersion")
stale = s.expr("version <= previous.version", {"version": newer, "previous.version": older})
reverse = s.expr("begin > end", {"begin": a, "end": b})
stale.case("edit_equal_version_rejected", [older == newer], True, "<=", "<")
stale.case("edit_rollback_rejected", [older > newer], True, "<=", "==")
reverse.case("edit_insert_zero_length", [a == b], False, ">", ">=")
reverse.case("edit_reversed_span", [a > b], True, ">", "<")
start, first, last, finish = s.capture(
    r"text = text\[(\d+)\.\.(\w+)\] \+ change.text \+ text\[(\w+)\.\.(text.size)\]"
)
bindings = {"begin": a, "end": b, "text.size": n}
left = bindings[first] - int(start)
right = bindings[last]
length = left + m + bindings[finish] - right
span = [0 <= a, a <= b, b <= n, m >= 0]
text = Array("text", IntSort(), IntSort())
insert = Array("insert", IntSort(), IntSort())


def splice(at, cut=left, tail=right, limit=None):
    return If(
        at < cut,
        text[at],
        If(at < (cut + m if limit is None else limit), insert[at - cut], text[tail + at - cut - m]),
    )


s.v(
    "edit_length_conservation",
    span,
    length,
    left + m + n - left,
    n - (b - a) + m,
    "suffix starts at begin",
)
s.v(
    "edit_unchanged_prefix",
    span + [0 <= j, j < a],
    splice(j),
    splice(j, cut=a - 1),
    text[j],
    "shorten prefix by one",
)
s.v(
    "edit_replacement_content",
    span + [0 <= j, j < m],
    splice(a + j),
    splice(a + j, limit=a + m - 1),
    insert[j],
    "truncate replacement",
)
s.v(
    "edit_shifted_suffix",
    span + [b <= j, j < n],
    splice(j + m - (b - a)),
    splice(j + m - (b - a), tail=b + 1),
    text[j],
    "skip first suffix byte",
)
s.v(
    "edit_empty_noop",
    span + [a == b, m == 0, 0 <= j, j < n],
    splice(j),
    splice(j, tail=b - 1),
    text[j],
    "duplicate preceding byte",
)
s.v("edit_full_range", span + [a == 0, b == n], length, length + n, m, "retain old document")
s.v(
    "edit_source_index_safe",
    span + [a + m <= j, j < length],
    right + j - left - m,
    right + j - left,
    lambda i: in_range(i, b, n - 1),
    "forget replacement displacement",
)
# Change 2 removes the insertion of change 1 from the intermediate snapshot.
s.v(
    "edit_sequential_insert_delete",
    span + [a == b, m > 0, j >= a, j < n],
    splice(j + m),
    text[j + m],
    text[j],
    "second edit reads original text",
)
secondBad = Bool("secondBad")
publish = And(Not(stale.val), Not(reverse.val), Not(secondBad))
s.v(
    "edit_batch_atomic",
    span + [newer > older, secondBad],
    If(publish, newer, older),
    If(Not(stale.val), newer, older),
    older,
    "publish after first edit",
)
s.discrepancy(
    "reversed_clamped_range",
    86,
    "begin > end",
    domain
    + [r == 97 for r in runes]
    + [
        a == offsetAt(col),
        b == offsetAt(target),
        col == 6,
        target == 5,
        col > target,
        Not(reverse.val),
        m == 1,
        n == byteAt[-1],
        length == 5,
    ],
    dict(startColumn=col, endColumn=target, begin=a, end=b, outputLength=length),
)

s = Source(SEM, "SemanticDocument.target").need(
    "if (FailedBody(position)) { return None }",
    "index.byFile.get(snapshot.uri) ?? return None",
    "return Some(occurrence.declaration)",
)
lastLine = Int("lastLine")
failed, available = Bools("failed available")
inside = s.expr(
    "position.line == found.start.line && position.line == found.end.line && position.character >= found.start.character && position.character < found.end.character",
    {
        "position.line": line,
        "found.start.line": j,
        "found.end.line": lastLine,
        "position.character": col,
        "found.start.character": a,
        "found.end.character": b,
    },
)
valid = [a >= 0, b > a, j == line, line == lastLine]
inside.case("link_left_boundary", valid + [col == a], True, ">=", ">")
inside.case("link_right_excluded", valid + [col == b], False, "<", "<=")
inside.case(
    "link_reject_multiline",
    [j == line, lastLine > line, col >= a, col < b],
    False,
    "position.line == found.end.line",
    "true",
)
s.v(
    "link_failed_body_unbound",
    [failed],
    And(Not(failed), available, inside.val),
    And(available, inside.val),
    False,
    "drop failed body guard",
)
s = Source(SEM, "SemanticDocument.exportedKey")
glob, noId, noPkg = Bools("global emptyId emptyPkg")
missing = s.expr(
    "!declaration.TestAttr(Attribute.GLOBAL) || declaration.exportId.isEmpty() || declaration.fullPackageName.isEmpty()",
    {
        "declaration.TestAttr(Attribute.GLOBAL)": glob,
        "declaration.exportId.isEmpty()": noId,
        "declaration.fullPackageName.isEmpty()": noPkg,
    },
)
missing.case("link_local_identity_private", [Not(glob)], True, "!", "")
missing.case(
    "link_export_needs_package",
    [glob, Not(noId), noPkg],
    True,
    "declaration.fullPackageName.isEmpty()",
    "false",
)
s = Source(SEM, "SemanticDocument.References").need(
    "if (let Some(declaration) <- target(position))", "results.add(occurrence.location)"
)
inc, decl = Bools("include declaration")
ref = s.expr(
    "occurrence.declaration == declaration && (includeDeclaration || !occurrence.isDeclaration)",
    {
        "occurrence.declaration": a,
        "declaration": b,
        "includeDeclaration": inc,
        "occurrence.isDeclaration": decl,
    },
)
ref.case("link_reject_shadow", [a != b], False, "&&", "||")
ref.case("link_hide_declaration", [a == b, decl, Not(inc)], False, "!", "")
ref.case("link_include_definition", [a == b, inc], True, "||", "&&")
s = Source(MAIN, "SemanticSnapshot.query")
(kind,) = s.capture(r'"kind", JsonString\("(\w+)"\)\), \("value", JsonString\(found.text\)')
hover = String("hover")
# Compare the protocol response tag. Markup syntax must stay literal.
s.v(
    "link_hover_plaintext",
    [Contains(hover, "["), Contains(hover, "](")],
    StringVal(kind) + hover,
    StringVal("markdown") + hover,
    StringVal("plaintext") + hover,
    "switch hover kind to markdown",
)

s = Source(SEM, "SemanticDocument.IsPluginMirror")
s.need(
    "if (!diag.isRefactor || pluginDiagnostics.isEmpty())",
    "for (record in pluginDiagnostics)",
    "continue",
    'if (diag.errorMessage == "[${record.pluginId}] " + unlocated + code + record.message) { return true }',
)
refactor, empty, located, pathMatch, msg = Bools("refactor empty located samePath message")
u, v = Ints("startLine startCol")
reject = s.expr(
    "!diag.isRefactor || pluginDiagnostics.isEmpty()",
    {"diag.isRefactor": refactor, "pluginDiagnostics.isEmpty()": empty},
)
skip = s.expr(
    "begin.fileID != 0 && (begin.line != Int64(span.startLine) || begin.column != Int64(span.startCol) || compiler.GetSourceManager().GetSource(begin.fileID).path != span.file)",
    {
        "begin.fileID != 0": located,
        "begin.line": line,
        "Int64(span.startLine)": u,
        "begin.column": col,
        "Int64(span.startCol)": v,
        "compiler.GetSourceManager().GetSource(begin.fileID).path != span.file": Not(pathMatch),
    },
)


def mirror(drop=reject.val, mismatch=skip.val, message=msg):
    return And(Not(drop), Not(mismatch), message)


normal = [refactor, Not(empty), located, msg]
s.v(
    "diagnostic_nonrefactor_retained",
    [Not(refactor)],
    mirror(),
    mirror(drop=empty),
    False,
    "omit refactor check",
)
s.v(
    "diagnostic_cross_file_distinct",
    normal + [Not(pathMatch)],
    mirror(),
    mirror(
        mismatch=skip("compiler.GetSourceManager().GetSource(begin.fileID).path != span.file", "false")
    ),
    False,
    "omit file comparison",
)
s.v(
    "diagnostic_location_exact",
    normal + [pathMatch],
    mirror(),
    mirror(mismatch=skip("||", "&&")),
    And(line == u, col == v),
    "require both coordinates to differ",
)
s.v(
    "diagnostic_message_exact",
    [Not(msg)],
    mirror(),
    mirror(message=True),
    False,
    "accept different message",
)
s.v(
    "diagnostic_unlocated_prefix_match",
    [Not(located), msg, refactor, Not(empty)],
    mirror(),
    mirror(mismatch=skip("begin.fileID != 0", "true")),
    True,
    "compare absent coordinates",
)
s = Source(MAIN, "SemanticSnapshot.publishAnalysis").need(
    "for (record in semantic.pluginDiagnostics)",
    "if (span.path != snapshot.uri) { continue }",
    "items.add(item)",
    "for (diag in semantic.records where !semantic.IsPluginMirror(diag))",
    "if (source.path != snapshot.uri) { continue }",
    "items.add(object",
)
plugin, front = Bools("pluginLocal frontendLocal")


def published(filtered):
    return count([plugin, And(front, Not(filtered))])


s.v(
    "diagnostic_one_per_mirror_pair",
    normal + [line == u, col == v, pathMatch, plugin, front],
    published(mirror()),
    published(False),
    1,
    "publish CLI mirror too",
)
s.v(
    "diagnostic_unrelated_preserved",
    [plugin, front, Not(msg)],
    published(mirror()),
    published(Not(mirror())),
    2,
    "invert mirror predicate",
)
s.discrepancy(
    "duplicate_plugin_records",
    676,
    "items.add(item)",
    [plugin, front, mirror(), published(mirror()) + If(plugin, 1, 0) == 2],
    dict(local=plugin, mirrored=mirror(), items=published(mirror()) + If(plugin, 1, 0)),
)

# Compose the scalar invariant with one line transition and a new scalar.
# CR consumes an optional LF, while an isolated LF consumes exactly one byte.
inv.need(
    "if (bytes[offset] == 13) { offset++",
    "offset < bytes.size && bytes[offset] == 10",
    "offset++ } line++; units = 0",
    "else if (bytes[offset] == 10) { offset++; line++; units = 0 }",
)
fwd.need(
    "if (bytes[offset] == 13) { offset++",
    "offset < bytes.size && bytes[offset] == 10",
    "offset++ } line++",
)
isCR, hasLF = Bools("isCR hasLF")
post = Int("postRune")
pair = And(isCR, hasLF)
lineStart = off + If(pair, 2, 1)
after = lineStart + utf8(post)
scan = crlf(updates={"bytes.size": after, "bytes[offset]": If(hasLF, 10, 65)})
bytesConsumed = If(And(isCR, scan), 2, 1)
twoLines = [off >= 1, scalar(post), Or(isCR, Not(hasLF)), col > 0]
fwd.v(
    "utf_next_line_byte_roundtrip",
    twoLines,
    off + bytesConsumed + utf8(post),
    off + 1 + utf8(post),
    after,
    "consume CRLF as CR only",
)
(reset,) = inv.capture(r"line\+\+; units = (\d+)")
inv.v(
    "utf_line_resets_column",
    twoLines,
    int(reset) + units(inv, post),
    col + units(inv, post),
    units(fwd, post),
    "retain previous line column",
)
s = Source(DOC, "DocumentStore.Open").need(
    "DocumentSnapshot(uri, version, text)", "documents[uri] = snapshot", "return snapshot"
)
docs = Array("snapshots", IntSort(), IntSort())
uri, otherUri = Ints("uri otherUri")
s.v(
    "edit_publish_other_uri_unchanged",
    [uri != otherUri],
    Store(docs, uri, newer)[otherUri],
    Store(docs, otherUri, newer)[otherUri],
    docs[otherUri],
    "write wrong URI slot",
)
s = Source(SEM, "SemanticDocument.location")
beginId, endId, beginLine, endLine = Ints("beginId endId beginLine endLine")
bad = s.expr(
    "begin.fileID == 0 || begin.fileID != end.fileID || begin.line < 1 || end.line < 1",
    {"begin.fileID": beginId, "end.fileID": endId, "begin.line": beginLine, "end.line": endLine},
)
bad.case("link_location_one_file", [beginId != endId], True, "begin.fileID != end.fileID", "false")
bad.case("link_location_one_based", [beginLine == 0], True, "begin.line < 1", "begin.line < 0")
nonpos = s.expr("last <= first", {"last": b, "first": a})
nonpos.case("link_location_nonempty", [a == b], True, "<=", "<")
