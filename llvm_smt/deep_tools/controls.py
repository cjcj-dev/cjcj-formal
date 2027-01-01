"""Path selection and ordered diagnostic suppression."""

from z3 import (
    And,
    Bool,
    BoolVal,
    Bools,
    Contains,
    If,
    IndexOf,
    Ints,
    Length,
    Not,
    Or,
    PrefixOf,
    String,
    SubString,
)
from vcgen import ROOT, Source

CTL = "cjlint/src/Controls"
s = Source(CTL, "DiagnosticControls.retain")
s.need(
    'replace("：", ":").split(":")[0]',
    "for (directive in ignores)",
    "return false",
    "excludes.fields.get(id)",
    'list.kind != "array"',
    "for (item in list.items)",
    "continue",
    "return false",
    "return true",
)
line, begin, end, col, target = Ints("line begin end column configured")
match, path, same, configured = Bools("sameRule pathMatch exactLine configured")
local = s.expr(
    "directive.rules.contains(id) && (finding.begin.line == directive.line || (directive.end > 0 && finding.begin.line > directive.line && finding.begin.line < directive.end))",
    {
        "directive.rules.contains(id)": match,
        "finding.begin.line": line,
        "directive.line": begin,
        "directive.end": end,
    },
)
region = [begin > 0, end > begin, line > 0]
local.case("lint_region_start", region + [line == begin, match], True, "==", "<")
local.case(
    "lint_region_exclusive_end",
    region + [line == end, match],
    False,
    "< directive.end",
    "<= directive.end",
)
local.case(
    "lint_region_interior",
    region + [begin < line, line < end, match],
    True,
    "> directive.line",
    "== directive.line",
)
local.case("lint_rule_isolation", region + [Not(match)], False, "&&", "||")
local.case("lint_single_line_only", [end == 0, match, line > begin, begin > 0], False, "==", ">=")
skip = s.expr(
    "!column.isEmpty() && column != finding.begin.column.toString()",
    {"column.isEmpty()": Not(configured), "column": target, "finding.begin.column.toString()": col},
)
conf = s.expr(
    "matchesExcludedPath(finding.file, path) && line == finding.begin.line.toString()",
    {"matchesExcludedPath(finding.file, path)": path, "line == finding.begin.line.toString()": same},
)


def retain(loc=local.val, ignore=skip.val, cfg=conf.val):
    return If(loc, False, If(ignore, True, Not(cfg)))


base = [Not(local.val), path, same, col > 0, target > 0]
s.v(
    "lint_column_wildcard",
    base + [Not(configured)],
    retain(),
    retain(ignore=skip("&&", "||")),
    False,
    "reject mismatches even without column",
)
s.v(
    "lint_column_exact",
    base + [configured, target != col],
    retain(),
    retain(ignore=False),
    True,
    "ignore configured column",
)
s.v(
    "lint_config_requires_both",
    [Not(local.val), Not(configured)],
    retain(),
    retain(cfg=conf("&&", "||")),
    Or(Not(path), Not(same)),
    "path or line",
)
s.v(
    "lint_inline_precedes_config", [local.val], retain(), retain(loc=False), False, "skip directive pass"
)
other = local(
    updates={"directive.rules.contains(id)": Not(match), "directive.line": begin + 1, "directive.end": 0}
)
s.v(
    "lint_later_directive_applies",
    [line == begin + 1, Not(match)],
    And(retain(), Not(other)),
    retain(),
    False,
    "stop at first nonmatching directive",
)

s = Source(CTL, "DiagnosticControls.directives")
s.need(
    'comment.Value().indexOf("cjlint-ignore")',
    'word == "-start"',
    'word == "-end"',
    "allRuleIds.contains(rule)",
    "comment.Begin().line",
    "if (start) { stack.add(directive) }",
    "else if (end)",
    "if (!stack.isEmpty())",
    "stack.remove(at: stack.size - 1)",
    "first.line < directive.line",
)
depth, inner, outer = Ints("depth inner outer")
pop = s.expr("stack.size - 1", {"stack.size": depth})
pop.case("lint_nested_region_lifo", [depth == 2], 1, "- 1", "- 2")
pop.case("lint_stack_pop_in_bounds", [depth >= 1], lambda k: And(k >= 0, k < depth), "- 1", "- 0")
close = s.expr("first.line < directive.line", {"first.line": begin, "directive.line": end})
close.case("lint_same_line_pair_ignored", [begin == end], False, "<", "<=")
startFlag, endFlag = Bools("startFlag endFlag")
s.v(
    "lint_start_precedes_end",
    [startFlag, endFlag, depth > 0],
    If(startFlag, depth + 1, If(endFlag, depth - 1, depth)),
    If(endFlag, depth - 1, depth + 1),
    depth + 1,
    "swap control branches",
)
(marker,) = s.capture(r'comment.Value\(\).indexOf\("([^"]+)"\)')
assert '"G.FUN.02"' in (ROOT / "packages/cjlint/src/Reference.cj").read_text()
comment = String("comment")
idx = IndexOf(comment, marker, 0)
suffix = SubString(comment, idx, Length(comment) - idx)
accepted = And(idx >= 0, PrefixOf(marker + " ", suffix), Contains(suffix, " !G.FUN.02"))
s.discrepancy(
    "embedded_directive",
    121,
    'indexOf("cjlint-ignore")',
    [comment == "// nocjlint-ignore !G.FUN.02", accepted, idx > 3],
    dict(comment=comment, offset=idx, parsed=accepted),
)
s.discrepancy(
    "multiline_directive",
    135,
    "comment.Begin().line",
    [
        comment == "/*\ncjlint-ignore !G.FUN.02 */",
        accepted,
        begin == 4,
        line == 5,
        end == 0,
        match,
        Not(local.val),
    ],
    dict(commentStart=begin, markerLine=line, suppressedOnMarker=local.val),
)

s = Source(CTL, "SourceSelection.selected")
s.need(
    "var index = rules.size - 1",
    "if (!rules[index].matches(path)) { index--; continue }",
    "if (!rules[index].include) { return false }",
    "index--",
    "return false",
    "return true",
    "return true",
)
hit = Bools("hit0 hit1 hit2")
inc = Bools("include0 include1 include2")
directory = Bools("dir0 dir1 dir2")
barrier = s.expr(
    "!rules[index].include && rules[index].directory && rules[index].matches(path)",
    {
        "rules[index].include": inc[0],
        "rules[index].directory": directory[0],
        "rules[index].matches(path)": hit[0],
    },
)
blocks = [
    barrier(
        updates={"rules[index].include": u, "rules[index].directory": d, "rules[index].matches(path)": h}
    )
    for u, d, h in zip(inc, directory, hit)
]


def selected(order=(0, 1, 2), bar=True, default=True):
    result = BoolVal(default)
    for i in order:
        result = If(hit[i], And(inc[i], Not(Or(blocks[:i])) if bar else True), result)
    return result


s.v(
    "lint_rule_order",
    [],
    selected(),
    selected((2, 1, 0)),
    And(Not(Or(blocks)), If(hit[2], inc[2], If(hit[1], inc[1], Or(Not(hit[0]), inc[0])))),
    "scan forward",
)
s.v(
    "lint_directory_veto",
    [blocks[0], inc[2], hit[2]],
    selected(),
    selected(bar=False),
    False,
    "skip earlier directory veto",
)
s.v(
    "lint_unmatched_default",
    [Not(Or(hit))],
    selected(),
    selected(default=False),
    True,
    "deny by default",
)
s.v(
    "lint_file_reinclude",
    [hit[0], Not(inc[0]), Not(directory[0]), hit[1], inc[1], Not(hit[2])],
    selected(),
    selected((0, 2)),
    True,
    "skip middle include",
)
s = Source(CTL, "PathExclusion.matches")
anchor = Bool("anchor")
cut = s.expr("anchored && start > 0", {"anchored": anchor, "start": begin})
cut.case("lint_anchored_at_root", [begin == 0, anchor], False, ">", ">=")
cut.case("lint_unanchored_suffix", [begin > 0, Not(anchor)], False, "&&", "||")
s = Source("cjlint/src/Main", "globMatch")
rec, slash = Bools("recursive slash")
stop = s.expr(
    "end == text.size || (!recursive && text[end] == b'/')",
    {"end": end, "text.size": depth, "recursive": rec, "text[end] == b'/'": slash},
)
stop.case("lint_star_segment_boundary", [end < depth, Not(rec), slash], True, "!recursive", "recursive")
stop.case("lint_recursive_across_slash", [end < depth, rec, slash], False, "!recursive", "true")
stop.case("lint_glob_end_of_path", [end == depth], True, "||", "&&")
