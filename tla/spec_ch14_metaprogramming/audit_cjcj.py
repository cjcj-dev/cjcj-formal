"""Read-only source probes. These are scoped evidence, not a Cangjie interpreter."""
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
DOC = Path("cangjie_spec/docs/Chapter_14_Metaprogramming.md")
SECTIONS = {
    "14.1": (15, "`quote` Expression and `Tokens` Type"),
    "14.1.1": (176, "Code Interpolation"),
    "14.1.2": (221, "Evaluation Rules for `quote` Expressions"),
    "14.2.1": (341, "Macro Declarations"),
    "14.2.2": (437, "Macro Invocations"),
    "14.2.4": (827, "Macro Scope and Package Imports"),
    "14.2.5": (917, "Nested and Recursive Macros"),
    "14.2.6": (1049, "Restrictions"),
}


class Source:
    def __init__(self, root):
        self.functions = {}
        self.files = {}
        self.findings = 0
        self.drift = 0
        manifest = json.loads((HERE / "anchors.json").read_text())
        for entry in manifest["anchors"]:
            path = entry["file"]
            if not (root / path).is_file():
                self.warn(f"missing {path}")
                continue
            src = (root / path).read_text()
            self.files[path] = src
            for name in entry["symbols"]:
                # Match declarations, excluding calls and comments. The selected
                # functions have their closing brace at declaration indentation.
                decl = re.search(r"(?m)^( *)\b(?:(?:public|private|internal|static) +)*func +"
                                 + re.escape(name) + r"\s*\(", src)
                if not decl:
                    self.warn(f"{path} missing declaration {name}")
                    continue
                end = re.search(r"(?m)^" + decl[1] + r"\}\s*$", src[decl.end():])
                if not end:
                    self.warn(f"cannot delimit {path} {name}")
                    continue
                body = src[decl.start():decl.end()+end.end()]
                self.functions[name] = path, src.count("\n", 0, decl.start())+1, body
            for pattern in entry.get("patterns", []):
                if not re.search(pattern, src):
                    self.warn(f"{path} missing anchor /{pattern}/")
        if not self.files:
            raise ValueError(f"no cjcj sources found under {root}")

    def warn(self, detail):
        self.drift += 1
        print(f"[SOURCE-DRIFT] {detail}")

    def body(self, name):
        return self.functions.get(name, ("", 0, ""))[2]

    def report(self, kind, section, lines, name, needle, detail):
        if name not in self.functions:
            return
        path, first, body = self.functions[name]
        if needle not in body:
            self.warn(f"{path} {name} lacks evidence {needle!r}")
            return
        line = first + body.count("\n", 0, body.index(needle))
        title = SECTIONS[section][1]
        print(f"[FIND-{kind}] {DOC}:{lines} §{section} {title} | "
              f"cjcj/{path}:{line} {name} | {detail}")
        self.findings += 1

    def trace(self, name, *steps):
        """Check source ordering within a function, including its actual operands."""
        body = self.body(name)
        p = 0
        for step in steps:
            i = body.find(step, p)
            if i < 0:
                self.warn(f"{name} could not confirm {step!r} in sequence")
                return
            p = i + len(step)


def audit(root):
    chapter = Path("/tmp") / DOC
    if chapter.is_file():
        lines = chapter.read_text().splitlines()
        for i, title in SECTIONS.values():
            if i > len(lines) or title not in lines[i-1]:
                raise ValueError(f"chapter heading drift at {DOC}:{i} ({title})")
    s = Source(root)
    body, report = s.body, s.report
    q = body("ParseQuoteTokens")
    s.trace("ParseQuoteDollarInterpolationWithParen", "Skip(TokenKind.DOLLAR)",
            "Skip(TokenKind.LPAREN)", "ParseExpr()", "!Seeing(TokenKind.RPAREN)",
            "DiagExpectedRightDelimiter")
    s.trace("ParseQuoteEscapeToken", "Skip(TokenKind.ILLEGAL)", "GetEscapeTokenKinds()",
            "tokens.add(Token(token.kind, token.Value()")
    s.trace("ParseQuoteTokens", "ParseQuoteEscapeToken(tokens)", "GenerateTokenPart(qe, tokens)",
            "ParseQuoteDollarInterpolationWithParen(qe)", "TokenKind.DOLLAR_IDENTIFIER",
            "ParseQuoteDollarInterpolation(qe)", "depth++", "parse_expect_escape_dollar_token", "depth--")
    if ("if (Seeing(TokenKind.RPAREN)) { 0 }" in q
            and "exprs.isEmpty" not in q + body("ParseQuoteExpr")):
        report("UNSOUND", "14.1", "32-34", "ParseQuoteTokens", "var depth:",
               "quote() takes the zero-iteration path despite quoteParameters requiring +.")
    if "tokens.add(token)" in q and not re.search(r"TokenKind\.AT\b|[Mm]acroCall", q):
        report("UNSOUND", "14.1", "107-109", "ParseQuoteTokens", "tokens.add(token)",
               r"quote(@) collects a bare literal @ without requiring \@ or a call.")
    if ("skipNL = false" in body("ParseQuoteExpr") and "TokenKind.NL" not in q
            and "TokenKind.NL && skipNL" in body("PeekView")):
        report("UNSOUND", "14.1", "83-95", "ParseQuoteTokens", "tokens.add(token)",
               r"quote(\nx\n) collects non-separating NL tokens in the parser's TokenPart.")
    if "ASTKind.TRY_EXPR" in body("ParseQuoteDollarInterpolationWithParen"):
        report("FP", "14.1.1", "181-199", "ParseQuoteDollarInterpolationWithParen",
               "ASTKind.TRY_EXPR", "The parser blacklists try expressions even for a valid ToTokens result.")
    s.trace("ParseMacroDecl", "CheckDeclarationInScope", "DiagExpectPublicBeforeMacroCall",
            "packageSpec", "parse_expected_macro_decl_define_in_macro_package")
    s.trace("ParseTopLevelDecl", "TokenKind.PUBLIC", "pkg.hasMacro", "!= ASTKind.MACRO_DECL",
            "DiagDeclarationInMacroPackage")
    s.trace("ParseMacroBody", "CheckMacroParamType", "MakeTokensRefType")
    if 'DiagMissingBody("macro"' in body("ParseMacroBody") and "TokenKind.ASSIGN" not in body("ParseMacroBody"):
        report("FP", "14.2.1", "350-355", "ParseMacroBody", 'DiagMissingBody("macro"',
               "public macro M(x: Tokens) = x reaches the missing-block diagnostic.")
    params = body("ParseMacroParameterList")
    limit = re.search(r"params\.size > (\d+)", params)
    if limit and int(limit[1]) != 2:
        report("FP" if int(limit[1]) < 2 else "UNSOUND", "14.2.1", "395",
               "ParseMacroParameterList", limit[0], "Parameter cap differs from two.")
    s.trace("ParseMacroParameterList", "params.isEmpty()", "params.size >",
            "CheckMacroParamType", "DiagMacroUnexpectNamedParam")
    s.trace("GetValidFuncDecl", "Attribute.MACRO_FUNC", "isMacroPackage",
            "argsSize != MACRO_ATTR_ARGS", "argsSize != MACRO_COMMON_ARGS",
            "argsSize1 == argsSize2", "macro_ambiguous_match")
    s.trace("evaluateNativeMacro", "invocation.hasAttr", "invokeAttrNativeMacro(macCall, attrBytes, inputBytes)",
            "invokeCommonNativeMacro(macCall, inputBytes)")
    s.trace("ParseMacroCallTokens", "Seeing(right)", "leftDepth--", "leftDepth == 0",
            "token.kind == left", "leftDepth++", "ParseMacroCallEscapeTokens")
    s.trace("ParseMacroCallEscapeTokens", "left == TokenKind.LSQUARE", "left == TokenKind.LPAREN",
            "Seeing(TokenKind.AT)")
    s.trace("preprocessTokens", 'Value() == "@"', "escapePosVec.add", "inputTokens.remove")
    scan = body("ParseMacroCallTokens")
    if "leftDepth == 0" in scan and "tokens.isEmpty()" not in scan:
        if ("invocation.args.isEmpty()" not in body("ParseMacroCallArgsWithParen")
                and "invocation.hasParenthesis ||" in body("CheckMacroCallArgs")):
            report("UNSOUND", "14.2.2", "495", "ParseMacroCallArgsWithParen",
                   "ParseMacroCallTokens(", "@M() accepts empty input under the grammar, contrary to the nonempty prose.")
        if ("invocation.attrs.isEmpty()" not in body("ParseMacroCallAttr") and
                re.search(r"if \(attrTokens\.isEmpty\(\)\)\s*\{\s*return true", body("CheckAttrTokens"))):
            report("UNSOUND", "14.2.2", "499", "CheckAttrTokens", "attrTokens.isEmpty()",
                   "@M[](x) passes the empty attribute check despite the nonempty prose.")
    if ("ASTKind.FUNC_PARAM" in body("IsValidMacroInputDeclKind")
            and "ParseParamInParamList" in body("ParseMacroCallDeclInput")):
        report("UNSOUND", "14.2.2", "455-472,663", "IsValidMacroInputDeclKind",
               "ASTKind.FUNC_PARAM", "The unparenthesized input whitelist includes function parameters.")
    # @! also starts annotations. Resolved macro calls receive a later error.
    s.trace("NeedCreateMacroCallTreeForFirstEval", "ResolveMacroCall", "CheckAttrTokens",
            "isCompileTimeVisible", "macro expansion cannot be prefixed")
    imports = body("CheckImports")
    if ("importSpec.IsReExport() && !pkg.isMacroPackage && packageValue.isMacroPackage" in imports
            and "!packageValue.isMacroPackage" not in imports and "importSpec.IsImportAll()" in imports):
        report("UNSOUND", "14.2.4", "873,895-900", "CheckImports", "importSpec.IsReExport()",
               "The one-way guard misses macro package C publicly importing ordinary B.* (example at 899).")
    s.trace("IsMacroCallReadyForEval", "for (child in macCall.children)", "MacroEvalStatus.SUCCESS",
            "successCount == macCall.children.size", "refreshMacroCallArgs(macCall, diag)")
    s.trace("refreshMacroCallArgs", "for (node in invocation.nodes)", "tokenPart.tokens",
            "childInv.newTokens", "appendTokens(invocation.args, tokensAfterEval)")
    s.trace("EvalMacros", "CreateMacroCallsTree()", "EvalMacroCalls()", "ReEvalAfterEvalMacroCalls()")
    s.trace("CreateMacroCallTree", "TokenKind.QUOTE", "ProcessTokensInQuoteExpr", "hasMacroCallToEval")
    nested = body("ProcessTokensInQuoteExpr")
    if ("interpBalance > 0 && tok.kind == TokenKind.AT" in nested
            and "TokenKind.QUOTE" not in nested and "CreateChildMacroCall(" in nested):
        report("UNSOUND", "14.1.2", "291-296,305-314", "ProcessTokensInQuoteExpr",
               "CreateChildMacroCall(", "In @O(quote($(quote(@I(x))))) a single interpolation flag "
               "can schedule the inner quoted @I prematurely.")
    s.trace("CheckParentContext", "TraverseParentMacroNode(this, parentStr)", "!success && report",
            "macro_assert_parent_context_failed", "return success")
    s.trace("SetItemMacroContext", "items.add(ItemInfo(key,", "ItemKind.TKS", "GetTokensFromNativeBuffer")
    s.trace("CollectChildMessages", "for (child in macCall.children)", "child.GetFullName()", "child.items")
    if ("TraverseMacroNode(this, childrenStr" in body("GetChildMessagesFromMacroContext")
            and "macroNode.GetFullName() == childName" in body("TraverseMacroNode")
            and "ChildMessage(childName, macroNode.items)" in body("TraverseMacroNode")):
        report("UNSOUND", "14.2.5", "928,951-969", "TraverseMacroNode",
               "ChildMessage(childName, macroNode.items)", 'Local @M(@M(x)) traversal starts at the caller. '
               'GetChildMessages("M") can include the outer map as its own child.')
    print(f"[SOURCE] {root}  {len(s.files)} files, {len(s.functions)} functions, "
          f"{s.drift} anchor/trace warnings, {s.findings} non-blocking findings")
