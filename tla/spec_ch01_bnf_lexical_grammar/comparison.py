"""Source table extraction and differential witnesses against cjcj::parse."""

import json
import re
import subprocess
import unicodedata
from collections import defaultdict
from itertools import product
from pathlib import Path

from check_spec_lex_bnf_smt import source_precedence
from grammar import (
    CONTEXT,
    ESCAPES,
    FLOAT,
    FLT_SUFFIX,
    HARD,
    INT_SUFFIX,
    INTEGER,
    ONCE,
    RANK,
)

HERE = Path(__file__).resolve().parent
LEX = "packages/lex/src/Lexer.cj"
TOK = "packages/lex/src/Tokens.cj"
EXPR = "packages/parse/src/ParseExpr.cj"
ATOM = "packages/parse/src/ParseAtom.cj"
CH = "cangjie_spec/docs/Chapter_01_Lexical_Structure.md "
BNF = "cangjie_spec/docs/Chapter_Appendix_BNF.md "
ID = CH + "§Identifiers and Keywords L17-63,79-126"
INT = CH + "§Integer Literals L261-305"
FLT = CH + "§Floating-Point Literals L336-378"
RUNE = CH + "§Rune Literals L509-540"
STR = CH + "§String Literals L419-445"
MULTI = CH + "§String Literals L452-478"
RAW = CH + "§String Literals L481-501"
NL = CH + "§Semicolons and Newlines L128-183"
COMMENTS = CH + "§Comments L630-650"
OPS = BNF + "§Expression Syntax L1135-1243,1651-1705"
HOLE = BNF + "§Expression Syntax L1339-1355"
BYTE = BNF + "§Lexical Grammar / Literals L288-322"
PKG = BNF + "§Package Declarations and Package Imports L424-430,456-462"
BC = CH + "§Boolean Literals L398-405"


class Audit:
    def __init__(self, root):
        self.files = {}
        self.issues = defaultdict(list)
        self.samples = []
        count = 0
        for entry in json.loads((HERE / "anchors.json").read_text())["anchors"]:
            path = entry["file"]
            src = (root / path).read_text()
            self.files[path] = src
            for symbol in entry["symbols"]:
                if not re.search(r"\b(?:func|class|let|enum|struct)\s+" + re.escape(symbol) + r"\b", src):
                    raise ValueError(f"broken anchor {path} {symbol}")
                count += 1
        print(f"[PASS] {count} symbol anchors in {len(self.files)} files under {root}")

    def at(self, file, marker, after=""):
        src = self.files[file]
        pos = src.index(marker, src.index(after))
        return f"{file}:{src.count(chr(10), 0, pos) + 1}"

    def finding(self, direction, cite, where, why, witness):
        group = self.issues[direction, cite, where, why]
        if witness not in group:
            group.append(witness)

    def report(self):
        for (direction, cite, where, why), examples in self.issues.items():
            print(f"[FIND-{direction}] {cite} | cjcj/{where} | {why} | " + ", ".join(map(repr, examples)))
        print(
            f"[AUDIT] {sum(map(len, self.issues.values()))} differences in {len(self.issues)} groups (non-blocking)"
        )

    def tables(self):
        # Use TokenKindIndex explicitly, not ordinal offsets in the enum.
        t = self.files[TOK]
        ix = {k: int(i) for k, i in re.findall(r"case TokenKind\.(\w+) => (\d+)", t)}
        tokens = re.findall(r'"([^"]*)"', t.split("let TOKENS:", 1)[1].split("= [", 1)[1].split("\n]", 1)[0])
        arr = t.split("let TOKEN_TO_OPERATOR_PRECEDENCE:", 1)[1].split("\n]", 1)[0]
        values = list(re.finditer(r"(\d+)u8", arr))
        if len(values) <= max(ix.values()) or len(tokens) <= max(ix.values()):
            raise ValueError("Incomplete token table")
        kinds = {tokens[i]: k for k, i in ix.items() if tokens[i]}
        ctx = set(
            re.findall(r"TokenKind\.(\w+)", t.split("func GetContextualKeyword()", 1)[1].split("}", 1)[0])
        )
        lookup = self.files[LEX].split("func LookupKeyword(", 1)[1].split("private func currentByte", 1)[0]
        names = dict(re.findall(r'"([a-zA-Z]\w*)"\s*=>\s*TokenKind\.(\w+)', lookup))
        # Disabled EH arms fall through to IDENTIFIER. get/set are text-tested.
        contextual = {w for w, k in names.items() if k in ctx}
        for word in ("get", "set"):
            if f'Value() == "{word}"' in self.files["packages/parse/src/ParseDecl.cj"]:
                contextual.add(word)
        hard = names.keys() - contextual
        for word in sorted(HARD ^ hard):
            site = self.at(LEX, f'"{word}"' if word in names else "func LookupKeyword")
            self.finding(
                "UNSOUND" if word in HARD else "FP",
                ID,
                site,
                "reserved word usable as name" if word in HARD else "ordinary name reserved",
                word,
            )
        for word in sorted(contextual ^ CONTEXT):
            self.finding(
                "UNSOUND" if word in contextual else "FP",
                ID,
                self.at(TOK, "TokenKind." + names[word], "func GetContextualKeyword")
                if word in contextual and word in names
                else self.at(TOK, "func GetContextualKeyword"),
                "extra contextual role" if word in contextual else "missing contextual role",
                word,
            )

        self.rank = {}
        self.loc = {}
        base = t.index("let TOKEN_TO_OPERATOR_PRECEDENCE:") + len("let TOKEN_TO_OPERATOR_PRECEDENCE:")
        for op in RANK:
            if op not in kinds:
                self.finding("FP", OPS, self.at(TOK, "let TOKENS:"), "missing operator", op)
                continue
            row = values[ix[kinds[op]]]
            self.rank[op] = int(row[1])
            self.loc[op] = f"{TOK}:{t.count(chr(10), 0, base + row.start()) + 1}"
        evidence = set(source_precedence(self.rank))
        # Cross-check the SMT projection with exhaustive finite enumeration.
        pairs = list(product(self.rank, repeat=2))
        extra = {("UNSOUND", a, b) for a, b in pairs if self.rank[a] < self.rank[b] and RANK[a] >= RANK[b]}
        missing = {("FP", a, b) for a, b in pairs if RANK[a] < RANK[b] and self.rank[a] >= self.rank[b]}
        if evidence != extra | missing:
            raise AssertionError("SMT and exhaustive source comparisons disagree")
        print(
            f"[SOURCE SMT] strict precedence Soundness {len(extra)} extra pairs, Completeness {len(missing)} missing pairs"
        )
        for direction, a, b in sorted(evidence):
            site = self.loc[a if RANK[a] == 5 else b]
            relation = "extra" if direction == "UNSOUND" else "missing"
            self.finding(direction, OPS, site, f"{relation} strict order (looser, tighter)", (a, b))
        diag = "packages/parse/src/ParserDiag.cj"
        once = self.files[diag].split("func IsNoneAssociative(", 1)[1].split("}", 1)[0]
        forbidden = {int(values[ix[k]][1]) for k in re.findall(r"Precedence\(TokenKind\.(\w+)\)", once)}
        for op, p in self.rank.items():
            if (p in forbidden) != (RANK[op] in ONCE):
                self.finding(
                    "FP" if p in forbidden else "UNSOUND",
                    OPS,
                    self.at(diag, "func IsNoneAssociative"),
                    "wrong chain restriction",
                    op,
                )
        print(f"[SOURCE] {len(HARD)} hard, {len(CONTEXT)} contextual, {len(self.rank)} operator spellings")

    def case(self, mode, source, expected, cite, site, label):
        if isinstance(expected, bool):
            expected = "ok" if expected else "!"
        self.samples.append((mode + source, expected, cite, site, label))

    def lexical(self):
        case = self.case
        for word in sorted(
            HARD
            | CONTEXT
            | {"with", "features", "common", "specific", "perform", "resume", "throwing", "handle"}
        ):
            marker = '"with"' if word == "with" else "func LookupKeyword"
            case("i", word, "!" if word in HARD else word, ID, self.at(LEX, marker), "ordinary identifier")
            raw = "`" + word + "`"
            case("i", raw, raw, ID, self.at(LEX, "func ScanBackquotedIdentifier("), "raw identifier")
        for s in ("_", "3abc", "\u0301x", "🙂", "a-b", "a.b", "a b", "a🙂", "_!", ""):
            for word in (s, "`" + s + "`"):
                case(
                    "i",
                    word,
                    "!",
                    ID,
                    self.at(
                        LEX, "func ScanBackquotedIdentifier(" if word.startswith("`") else "func ScanBase("
                    ),
                    "invalid name",
                )
        for s in ("试验", "_1", "__", "a\u0301", "A\u030a", "가", "K", "a\u00b7", "\U00011f02", "\U00031350"):
            for tick in ("", "`"):
                case(
                    "i",
                    tick + s + tick,
                    tick + unicodedata.normalize("NFC", s) + tick,
                    ID,
                    self.at(LEX, "func NormalizeIdentifierNFC"),
                    "XID / NFC key",
                )
        for s in ("a.b", "a b", "a-b", "if"):
            case(
                "p",
                "import " + "`" + s + "`" + ".foo\n",
                False,
                PKG,
                self.at(
                    "packages/parse/src/ParseImports.cj", "curIdent = ExpectPackageIdentifierWithPos(content"
                ),
                "raw package prefix",
            )
        for word in ("false", "true", "True", "FALSE"):
            case(
                "l",
                word,
                "bool_literal" if word in HARD else "!",
                BC,
                self.at(LEX, "func LookupKeyword"),
                "boolean",
            )
        for word in ("from", "with", "get", "set", "common", "specific", "features"):
            case(
                "p",
                "func f() { let " + word + " = 0 }",
                word not in HARD,
                ID,
                self.at(LEX, '"with"' if word == "with" else "func LookupKeyword"),
                "binding name",
            )
        self.numbers()
        self.strings()

    def numbers(self):
        literals = set()
        for pre, run, sfx in product(
            ("", "0b", "0B", "0o", "0O", "0x", "0X"),
            ("", "0", "1", "01", "0_", "0_1", "1__2_", "_1", "2", "7", "8", "9", "F", "aB_", "G"),
            ("", *INT_SUFFIX, "i0", "u128", "I32"),
        ):
            if run or pre:
                literals.add(pre + run + sfx)
        for pre, body, exp, sfx in product(
            ("", "0x", "0X"),
            ("0", "0_", "1", "1_", "01", "1.", "1.0", ".01", ".f", "1.a", "1._2", "0_.1"),
            ("", "e0", "E-03", "e+2", "e_2", "e", "p0", "P-1", "p+1", "p_2"),
            ("", *FLT_SUFFIX, "f8"),
        ):
            literals.add(pre + body + exp + sfx)
        for s in sorted(literals):
            if INTEGER.fullmatch(s):
                expected = "integer_literal"
            elif FLOAT.fullmatch(s):
                expected = "float_literal"
            else:
                expected = "!"
            is_float = "." in s or re.search("[pP]" if s.startswith(("0x", "0X")) else "[eE]", s)
            site = "func ScanNumber("
            if s.startswith("0_") and is_float:
                site = "func IsIllegalStartDecimalPart"
            elif "p" in s.lower() or "e" in s.lower():
                site = "func ProcessNumberExponentPart"
            elif s.endswith(INT_SUFFIX):
                site = "func ProcessIntegerSuffix"
            elif s.endswith(FLT_SUFFIX):
                site = "func ProcessFloatSuffix"
            self.case("l", s, expected, FLT if is_float else INT, self.at(LEX, site), "numeric literal")

    def strings(self):
        def lit(s, kind, cite, marker, file=LEX):
            self.case("l", s, kind, cite, self.at(file, marker), "literal")

        for q in ("'", '"'):
            triple = q * 3
            for x in [
                "a",
                "仓",
                "🙂",
                *["\\" + c for c in ESCAPES],
                *["\\u{" + "0" * n + "1}" for n in range(8)],
            ]:
                lit("r" + q + x + q, "char_literal", RUNE, "func ScanChar(")
                lit(q + x + q, "string_literal", STR, "func ProcessEscape(")
            for x in ("", "ab", "\n", "\\q", "\\u{}", "\\u{000000041}", "\\u{G}"):
                lit("r" + q + x + q, "!", RUNE, "func ScanChar(")
                lit(q + x + q, "string_literal" if x in ("", "ab") else "!", STR, "func ScanStringOrJString")
            lit(
                "r" + q + "\r" + q,
                "!",
                RUNE,
                "if (currentChar == quoteChar || IsCurrentCharLineTerminator())",
            )
            lit(q + "\r" + q, "!", STR, "else if (IsCurrentCharLineTerminator() || currentChar == -1)")
            lit("r" + q + "a", "!", RUNE, "func ScanChar(")
            lit(q + "x", "!", STR, "func ScanStringOrJString")
            lit(q + "x" + q + q + "y" + q, "!", STR, "func ScanStringOrJString")
            lit(triple + "x" + triple, "!", MULTI, "func ScanMultiLineString")
            lit(triple + "\nx", "!", MULTI, "func ScanMultiLineString")
            for nl in ("\n", "\r\n"):
                lit(triple + nl + "a\nb" + triple, "multiline_string", MULTI, "func ScanMultiLineString")
            for n in (1, 2, 3, 7):
                h = "#" * n
                raw = h + q
                for run in (n - 1, n, n + 1):
                    lit(
                        raw + "text" + q + "#" * run,
                        "multiline_raw_string" if n == run else "!",
                        RAW,
                        "func ScanMultiLineRawString",
                    )
                lit(
                    raw + "a" + q + h[:-1] + "\nb" + q + h,
                    "multiline_raw_string",
                    RAW,
                    "func ScanMultiLineRawString",
                )
                lit(raw + "x" + q + h + "y" + q + h, "!", RAW, "func ScanMultiLineRawString")
                text = r"\q\n${x}"
                self.case(
                    "v",
                    raw + text + q + h,
                    text,
                    RAW,
                    self.at(ATOM, "isRawString: true"),
                    "verbatim raw value",
                )
            for x in (
                "a",
                ";a;;b;",
                "let a = 1; a",
                "{ => 1 }",
                '"}"',
                "/* } */ a",
                '##"}"##',
                "",
                ";",
                "a b",
                "a\nb",
                "a // }\n",
                "\na;",
                "a +",
            ):
                valid = x not in ("", ";", "a b", "a +")
                lit(
                    q + "${" + x + "}" + q,
                    "string_literal" if valid and "\n" not in x else "!",
                    HOLE,
                    "func ParseInterpolationExpr",
                    ATOM,
                )
                lit(
                    triple + "\n${" + x + "}" + triple,
                    "multiline_string" if valid else "!",
                    HOLE,
                    "func ParseInterpolationExpr",
                    ATOM,
                )
            lit(q + "${a" + q, "!", HOLE, "func ScanInterpolationStringLiteralHoleBalancedText(")
            lit(q + r"\${}" + q, "string_literal", STR, "func ScanStringOrJString")
        lit('"${#"a\nb"#}"', "!", STR, "if (!ScanMultiLineRawString(pCurrent,")
        lit('"${"""\nx"""}"', "!", STR, "return ScanMultiLineString(pCurrent")
        lit(
            'J"x"',
            "!",
            BNF + "§Expression Syntax L1317-1337",
            "return ScanStringOrJString(pStart, needStringParts: false, isJString: true)",
        )
        lit("b'\"'", "!", BYTE, "var token = ScanChar(pStart, isByteLiteral: true)")
        lit('b"abc"', "byte_string_array_literal", BYTE, "func IsCharOrString")

    def syntax(self):
        for source, ok in (
            ("a //tail", True),
            ("a //x\nb", False),
            ("a //x\rb", False),
            ("a //x\r\n+ b", True),
            ("a/**/ + b", True),
            ("a/*x*/b", False),
        ):
            self.case(
                "e",
                source,
                ok,
                COMMENTS,
                self.at(
                    LEX, "while (currentChar != -1 && !IsCurrentCharLineTerminator())", "func ScanComment("
                ),
                "comment boundary",
            )
        for n in (1, 2, 3, 8, 24):
            for k in (n - 1, n, n + 1):
                self.case(
                    "e",
                    "a" + "/* " * n + "body\n" + " */" * k,
                    k == n,
                    COMMENTS,
                    self.at(LEX, "func ScanMultiLineComment"),
                    "nesting depth at EOF",
                )
        for newline in ("\n", "\r\n"):
            for op in RANK:
                self.case(
                    "e",
                    "a" + newline + op + " b",
                    True,
                    NL,
                    self.at(EXPR, "if (newlineSkipped && (token.kind == TokenKind.SUB"),
                    "longest expression before operator",
                )
                self.case(
                    "e",
                    "a " + op + newline + "b",
                    True,
                    NL,
                    self.at(EXPR, "func ParseExprWithRightExprOrType"),
                    "continuation after operator",
                )
            for left, right, accept, marker in (
                ("!", "x", False, "func ParseUnaryExpr"),
                ("-", "x", False, "func ParseUnaryExpr"),
                ("a", "(x)", False, "!newlineSkipped && Skip(TokenKind.LPAREN)"),
                ("a", "[x]", False, "!newlineSkipped && Skip(TokenKind.LSQUARE)"),
                ("a", "++", False, "func ParseIncOrDec"),
                ("a", ".b", True, "func ParseBaseExpr"),
            ):
                self.case(
                    "e", left + newline + right, accept, NL, self.at(EXPR, marker), "one expression across NL"
                )
            self.case(
                "c",
                "$" + newline + "x",
                False,
                NL,
                self.at("packages/parse/src/ParsePattern.cj", "func ParsePattern("),
                "constant pattern cannot cross NL",
            )
        for sep in (";", "\n", "\r\n", " ", "\t", "\f"):
            self.case(
                "p",
                "func f() { a" + sep + "b }",
                sep in (";", "\n", "\r\n"),
                NL,
                self.at(EXPR, "func ParseExpressionOrDeclarations"),
                "statement termination",
            )
        for a, b in product(RANK, repeat=2):
            # A digit after < prevents interpreting that symbol as type arguments.
            mid = "1" if a == "<" else "b"
            s = f"a {a} {mid} {b} c"
            left, right = str(6 + len(a)), "3"  # root column for left/right nested AST
            i, j = RANK[a], RANK[b]
            site = self.loc.get(a, self.at(EXPR, "func Precedence"))
            if j == 0 or (i == j and i in ONCE) or (a in ("is", "as") and j >= 10):
                expected = "!"
                site = self.at(
                    EXPR,
                    "if (base.astKind == ASTKind.IS_EXPR"
                    if a in ("is", "as")
                    else "func CheckLeftExpression",
                )
            elif i == j:
                # '*': both associations conform to the flat production.
                expected = (left, right)
            else:
                expected = left if i > j else right
                if j == 5:
                    site = self.loc.get(b, site)
            self.case("r", s, expected, OPS, site, "infix AST root column")
        for s, op in (
            ("a .. b : c | d", ".."),
            ("a ..= b : c == d", "..="),
            ("a .. b : c && d", "&&"),
            ("-a ** b", "**"),
            ("!a && b", "&&"),
            ("a() + b[0]", "+"),
            ("a++ ** b", "**"),
        ):
            self.case(
                "r",
                s,
                str(s.index(op) + 1),
                OPS,
                self.at(EXPR, "range.stepExpr = ParseExpr" if ":" in s else "func ParseUnaryExpr"),
                "root column",
            )
        for s in ("a .. b | c .. d", "a .. b : c .. d", "a .. b == c .. d"):
            self.case("e", s, False, OPS, self.at(EXPR, "func RegisterRightExpr"), "nonrecursive range")
        for s, ok in (
            ("_ = a", True),
            ("_ += a", False),
            ("(a,b) = c", True),
            ("(a,b) += c", False),
            ("f() = x", False),
            ("a.b = c", True),
            ("a[0] += c", True),
        ):
            self.case("e", s, ok, OPS, self.at(EXPR, "func IsLeftValueExpression("), "assignment")
        for s, ok in (
            ("a++", True),
            ("++a", False),
            ("a++--", False),
            # f()++ and 1++ are rejected as non-lvalue ++ operands (early in cjcj ParseExpr.cj,
            # semantically in upstream); count semantic rejection as rejected.
            ("f()++", False),
            ("1++", False),
            ("a++()", False),
            ("a.b[0]--", True),
            ("!-a", True),
            ("~a", False),
            ("+a", False),
        ):
            self.case(
                "e",
                s,
                ok,
                OPS,
                self.at(EXPR, "let validSuffix" if s.endswith(("++", "--")) else "func ParseUnaryExpr"),
                "syntactic postfix/prefix",
            )

    def compare(self, binary, env):
        self.lexical()
        self.syntax()
        result = subprocess.run(
            [binary, *[s[0] for s in self.samples]],
            cwd=binary.parent,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=True,
        )
        rows = result.stdout.splitlines()
        if len(rows) != len(self.samples) or any(not r.startswith(">") for r in rows):
            raise RuntimeError(f"invalid probe protocol {len(rows)} rows for {len(self.samples)} inputs")
        ties = {}
        for (arg, expected, cite, site, label), row in zip(self.samples, rows):
            actual = row[1:]
            choices = expected if isinstance(expected, tuple) else (expected,)
            if actual in choices:
                if len(choices) == 2:
                    op, op2 = arg[1:].split()[1::2]
                    if op == op2:
                        ties[op] = "left" if actual == choices[0] else "right"
                continue
            if actual != "!":
                self.finding(
                    "UNSOUND",
                    cite,
                    site,
                    f"{label} produced {actual!r}, expected rejection"
                    if expected == "!"
                    else f"{label} produced {actual!r}, expected {choices!r}",
                    arg[1:],
                )
            if expected != "!":
                self.finding("FP", cite, site, f"{label} missing {choices!r}", arg[1:])
        print(f"[PROBE] {len(rows)} inputs including {len(RANK) ** 2} ordered operator pairs")
        for side in ("left", "right"):
            print(f"[OBSERVED] {side} fold on repeated operators", *[k for k, v in ties.items() if v == side])
