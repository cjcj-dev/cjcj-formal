"""Frozen transcription, independent of checkout tables. See RULES.md."""

import re

# Chapter 01, Identifiers and Keywords, tables 88-110 and 122-125.
HARD = frozenset(
    """
as break Bool case catch class const continue Rune do else enum extend for from
func false finally foreign Float16 Float32 Float64 if in is init inout import
interface Int8 Int16 Int32 Int64 IntNative let mut main macro match Nothing
operator prop package quote return spawn super static struct synchronized try
this true type throw This unsafe Unit UInt8 UInt16 UInt32 UInt64 UIntNative
var VArray where while
""".split()
)
CONTEXT = frozenset("abstract open override private protected public redef get set sealed internal".split())

# BNF 1135-1235, 1651-1705. Infix layers from outermost to innermost.
LAYERS = tuple(
    tuple(s.split())
    for s in (
        "= += -= **= *= /= %= &&= ||= &= |= ^= <<= >>=",
        "|> ~>",
        "??",
        "||",
        "&&",
        ".. ..=",
        "|",
        "^",
        "&",
        "!= ==",
        "< > <= >= is as",
        "<< >>",
        "+ -",
        "* / %",
        "**",
    )
)
RANK = {op: i for i, ops in enumerate(LAYERS) for op in ops}
ONCE = {0, 5, 9, 10}
INT_SUFFIX = tuple(s + w for s in "iu" for w in ("8", "16", "32", "64"))
FLT_SUFFIX = ("f16", "f32", "f64")
# Chapter 01 261-305, 336-378. Zero-only DecimalLiteral differs from DecimalFragment.
D = r"[0-9][0-9_]*"
H = r"[0-9a-fA-F][0-9a-fA-F_]*"
DEC = r"(?:0|[1-9][0-9_]*)"
INTEGER = re.compile(
    r"(?:0[bB][01][01_]*|0[oO][0-7][0-7_]*|" + DEC + "_*|0[xX]" + H + ")(?:" + "|".join(INT_SUFFIX) + ")?"
)
E = "[eE]-?" + D
FLOAT = re.compile(
    r"(?:"
    + DEC
    + E
    + "|"
    + DEC
    + r"?\."
    + D
    + "(?:"
    + E
    + ")?)(?:"
    + "|".join(FLT_SUFFIX)
    + ")?|0[xX](?:"
    + H
    + r"|"
    + "(?:"
    + H
    + r")?\."
    + H
    + ")[pP]-?"
    + D
)
ESCAPES = "tbrn'\"\\fv0$"
