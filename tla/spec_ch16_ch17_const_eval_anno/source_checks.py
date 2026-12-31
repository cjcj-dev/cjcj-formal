"""Guard-level projections of cjcj. No source or build files are changed.

Inputs are read from anchored declarations on each run. A projection covers
only the guards named here. Cross-pass interpretations and actual probe
outcomes for the inspected checkout are documented in RULES.md.
"""

import json
import re
from pathlib import Path

import z3 as z

from check_spec_const_anno_smt import TARGETS, TIMEOUT
from probes import CASES

HERE = Path(__file__).resolve().parent
CE = "ConstEvaluationChecker"
ANN = "TypeCheckAnnotation"
LATE = "ArenaLatePasses"
EXPR = "Ch16 §Const Expressions"
FN = "Ch16 §Const Functions"
CUSTOM = "Ch17 §Custom Annotations"
GRAMMAR = "Ch17 §Annotations (annotationArgumentList) L36-47"


class Sources:
    def __init__(self, root):
        self.functions = {}
        manifest = json.loads((HERE / "anchors.json").read_text())
        total = 0
        for entry in manifest["anchors"]:
            if entry["repo"] != "cjcj" or entry["model"] != "SpecConstAnno.tla":
                raise ValueError(f"unexpected anchor {entry}")
            path = entry["file"]
            source = (root / path).read_text()
            for symbol in entry["symbols"]:
                decl = re.search(
                    r"(?m)^([ \t]*)(?:(?:private|internal|public|static|open|override) +)*"
                    r"(?:func|class|struct|enum) +" + re.escape(symbol) + r"\b",
                    source,
                )
                if not decl:
                    raise ValueError(f"missing declaration {path} {symbol}")
                # Use the declaration's own indentation to delimit the body.
                start = decl.start()
                end = re.search(r"(?m)^" + decl[1] + r"\}[ \t]*$", source[start:])
                if not end:
                    raise ValueError(f"cannot delimit {symbol} in {path}")
                body = source[start : start + end.end()]
                self.functions[Path(path).stem, symbol] = (path, source.count("\n", 0, start) + 1, body)
                total += 1
        print(f"[anchors] {total} declarations in {len(manifest['anchors'])} cjcj files")

    def body(self, file, symbol):
        return self.functions[file, symbol][2]

    def loc(self, file, symbol, fragment):
        path, first, body = self.functions[file, symbol]
        if fragment not in body:
            raise ValueError(f"source projection needs review at {path}:{first} ({symbol}, {fragment!r})")
        return f"{path}:{first + body.count(chr(10), 0, body.index(fragment))}"


class Comparison:
    def __init__(self):
        self.count = self.findings = 0

    def check(self, section, where, label, spec, observed, domain=True, probes=""):
        """Seek both kinds of difference, never count unknown as agreement."""
        self.count += 1
        for probe in probes.split():
            if probe not in CASES:
                raise ValueError(probe)
        for tag, goal in [("UNSOUND", z.And(observed, z.Not(spec))), ("FP", z.And(spec, z.Not(observed)))]:
            solver = z.Solver()
            solver.set(timeout=TIMEOUT)
            solver.add(domain, goal)
            result = solver.check()
            if result == z.unknown:
                raise RuntimeError(solver.reason_unknown())
            if result == z.sat:
                self.findings += 1
                witness = " ".join(str(solver.model()).split())
                suffix = f"  probes={probes}" if probes else ""
                if witness != "[]":
                    suffix += "  " + witness
                print(f"[FIND-{tag}] cangjie_spec {section} | cjcj {where} | {label}{suffix}")


def const_rules(s, diff):
    body, loc = s.body, s.loc
    cls = "ChkClassDeclHasConstInitNoVarMember"
    static, mutable = z.Bools("static variableIsVar")
    reject_var = "vda.isVar" in body(CE, cls)
    skip_static = "Attribute.STATIC" in body(CE, cls)
    diff(
        "Ch16 §const init L337",
        loc(CE, cls, "vda.isVar"),
        "class const init rejects a static var",
        z.Or(static, z.Not(mutable)),
        z.Not(z.And(reject_var, mutable, z.Or(z.Not(static), not skip_static))),
        probes="static-field",
    )
    helper = body(CE, "IsTupleOrVArrayExpr")
    sub = body(CE, "ChkSubscriptExpr")
    tup, va, operands = z.Bools("tuple VArray operands")
    diff(
        EXPR + " L194",
        loc(CE, "ChkSubscriptExpr", "!IsTupleOrVArrayExpr"),
        "indexing admits VArray as well as tuple",
        z.And(tup, operands),
        z.And(
            operands,
            z.Or(
                z.And(tup, "ty.IsTuple()" in helper),
                z.And(va, "as VArrayTy" in helper and "ChkExpr(indexExpr" in sub),
            ),
        ),
        z.Not(z.And(tup, va)),
        "varray-index varray-bad-arg",
    )
    ref = body(CE, "ChkRefExpr")
    strong = "!vd.isConst" in body(CE, "ChkVarDeclAbstract")
    weak_only = "isWeak && ContainsConstDecl(inConstFunc, target)" in ref
    diff(
        EXPR + " L170, §Const Contexts L216",
        loc(CE, "ChkRefExpr", "ContainsConstDecl(inConstFunc"),
        "nested const initializer rejects a const-function parameter or local (see scope note)",
        True,
        not (strong and weak_only),
        probes="weak-param param-let",
    )
    extend = body(CE, "ChkExtendDecl")
    diff(
        FN + " L239",
        loc(CE, "ChkExtendDecl", "ChkAllDeclsByWalk(decl)"),
        "extension loses unqualified instance fields, explicit this works",
        True,
        "structOrClassMembers =" in extend or "ContainsConstDecl(structOrClassMembers" not in ref,
        probes="extend-read extend-this",
    )
    rules = body("ParseModifiersRules", "ExtendBodyFuncRule")
    diff(
        FN + " L267",
        loc("ParseModifiersRules", "ExtendBodyFuncRule", "modifier == TokenKind.CONST"),
        "struct extension permits a mut const instance function",
        False,
        "TokenKind.CONST) { return NoConflicts()" in rules
        and "return MutStatic()" in rules
        and "Attribute.MUT" not in extend,
        probes="extend-mut",
    )
    filt = body("TypeCheckReference", "TypeCheckReferenceFilterAndGetTargetsOfObjAccess")
    diff(
        FN + " in Interfaces L313",
        loc("MemberAccess", "GetObjMemberAccessTarget", "baseExprTy as InterfaceTy")
        + " + "
        + loc("TypeCheckReference", "TypeCheckReferenceFilterAndGetTargetsOfObjAccess", "ma.targets.add"),
        "interface-typed receiver calls a const member outside a generic constraint",
        False,
        "IsConst()" not in filt
        and "Attribute.STATIC" in filt
        and "IsConst()" not in body("MemberAccess", "GetObjMemberAccessTarget"),
        probes="iface",
    )
    desugar = body(CE, "ChkDesugarExpr")
    diff(
        EXPR + " L194 (intrinsic member reading)",
        loc("MemberAccess", "GetObjMemberAccessTarget", "ma.desugarExpr = literalExpr")
        + " + "
        + loc(CE, "ChkDesugarExpr", "DiagExpectConstExpr"),
        "VArray.size lowers to a literal which the desugaring path rejects (conditional)",
        True,
        "ASTKind.LIT_CONST_EXPR" in desugar,
        probes="varray-size",
    )

    # Additional source guards are drift checks only.
    for section, file, fun, guard, label in [
        (
            "Ch16 §const Variables L14",
            "ParseDecl",
            "CheckVarDeclModifiers",
            "DiagConstVariableExpectedInitializer",
            "initializer required",
        ),
        (
            "Ch16 §const Variables L59",
            "ParseDecl",
            "CheckVarDeclModifiers",
            "DiagConstVariableExpectedStatic",
            "static field required",
        ),
        (EXPR + " L162", CE, "ChkLitConstExpr", "lit.siExpr", "reject interpolation"),
        (EXPR + " L166", CE, "ChkArrayLit", "IsStructArrayExpr(arrayLit)", "reject Array"),
        (
            EXPR + " L178",
            CE,
            "ChkCallExpr",
            "ChkOptionalExpr(arg.expr, isWeak)",
            "check all call arguments",
        ),
        (FN + " L247", CE, "ChkVarDeclAbstract", "DiagDefineVarInConstFunction", "reject var local"),
        (
            FN + " in Interfaces L305",
            "StructInheritanceChecker",
            "AcceptsConstraints",
            "req.IsConst() && !impl.IsConst()",
            "const implementation required",
        ),
        (
            "Ch16 §const init L345",
            CE,
            "ChkDeclHasConstAllConstInitializers",
            "ChkExpr(initExpr, false)",
            "check instance defaults",
        ),
        (
            "Ch16 §const init L349",
            CE,
            "ChkAssignExpr",
            "ContainsConstDecl(structOrClassMembers, target)",
            "restrict assignment target",
        ),
        (
            CUSTOM + " L85",
            "TypeCheckClassLike",
            "TypeCheckClassLikeCheckAnnotationHasConstInit",
            "IsInstanceConstructor(decl) && decl.IsConst()",
            "require instance const init",
        ),
        (
            CUSTOM + " L147",
            CE,
            "ChkAnnotations",
            "ChkExprChildren(array.children, true)",
            "check desugared annotations",
        ),
        (
            CUSTOM + " L218",
            ANN,
            "CheckAnnotationDecl",
            'GetCoreDecl<EnumDecl>("AnnotationKind")',
            "type target array",
        ),
        (
            "Ch4 §Arithmetic Expressions L2600",
            "BCHIRInterpreter",
            "PushIfNotOverflow",
            "overflow && strategy == OverflowStrategy.THROWING",
            "dispatch throwing overflow",
        ),
        (
            "Ch4 §Arithmetic Expressions L2595",
            "OverflowChecking",
            "IsSignedModOverflow",
            "return IntOverflowResult(false, 0)",
            "MIN % -1 yields zero",
        ),
        (
            "Ch16 §Const Contexts L210",
            "BCHIRInterpreter",
            "BinRegOpInt",
            "&& rhs == 0",
            "check zero divisor",
        ),
        (
            "Ch16 §Const Contexts L210",
            "BCHIRInterpreter",
            "ReportConstEvalException",
            "interpreterError = true",
            "record uncaught failure",
        ),
    ]:
        # A missing substring by itself does not establish a semantic change.
        if guard not in body(file, fun):
            print(
                f"[REVIEW] cangjie_spec {section} | cjcj {loc(file, fun, 'func ' + fun)} | "
                f"unrecognized guard for {label}"
            )


def annotation_rules(s, diff):
    body, loc = s.body, s.loc
    syntax = body("ParseAnnotations", "ParseAnnotationArguments")
    diff(
        GRAMMAR,
        loc("ParseAnnotations", "ParseAnnotationArguments", "if (Skip(TokenKind.RSQUARE))"),
        "empty argument list accepted",
        False,
        bool(re.search(r"if \(Skip\(TokenKind.RSQUARE\)\) \{\s*anno.rsquarePos = .*?\s*break", syntax)),
        probes="empty-args empty-meta",
    )
    diff(
        GRAMMAR,
        loc("ParseAnnotations", "ParseAnnotationArguments", "if (Seeing(TokenKind.RSQUARE))"),
        "optional trailing comma diagnosed",
        True,
        not re.search(r"if \(Seeing\(TokenKind.RSQUARE\)\) \{\s*DiagExpectCharacter", syntax),
        probes="comma comma-meta",
    )
    place = "CheckCustomAnnotationPlace"
    diff(
        CUSTOM + " L67,229-265,291-303",
        loc(ANN, place, "decl.astKind == ASTKind.FUNC_PARAM"),
        "parameter of local function admitted",
        False,
        "(decl.astKind == ASTKind.FUNC_PARAM && decl.outerDecl.isSome())" in body(ANN, place),
        probes="local-param",
    )
    # Const declarations replace the normal walk with ChkFuncBody. It visits
    # default values but skips annotations on the parameters themselves.
    walk = body(CE, "ChkAllDeclsByWalk")
    skipped = bool(
        re.search(
            r"if \(decl.IsConst\(\)\) \{\s*result.value = ChkConstDecl.*?\n\s*return VisitAction.SKIP_CHILDREN",
            walk,
        )
    )
    params = body(CE, "ChkFuncBody")
    visits = any(token in params for token in ["ChkAnnotations(param", "ChkAllDeclsByWalk(param"])
    at = (
        loc(CE, "ChkAllDeclsByWalk", "result.value = ChkConstDecl")
        + " + "
        + loc(CE, "ChkFuncBody", "for (param in")
    )
    for lines, label, names in [
        (
            "L147",
            "non-const argument on const function/init parameter",
            "bad-param-anno bad-init-param bad-param-used",
        ),
        ("L136", "ordinary constructor overload on const function parameter", "ctor-arg"),
    ]:
        accepted = skipped and not visits
        if lines == "L136":
            accepted &= "IsConst()" not in body("CallExpr", "RemoveNonAnnotationCandidates")
        diff(CUSTOM + " " + lines, at, label, False, accepted, probes=names)

    # Compare all explicit masks and omission to CheckWire/Check. Use the
    # actual emitted category names, not numbers assigned by this suite.
    wire = body(LATE, "CheckWire")
    categorizer = body(LATE, "FunctionTarget")
    # Keep positions so exchanging two categories cannot preserve the test.
    wire_sites = re.findall(r'"([A-Z]\w+)"', wire)
    function_sites = re.findall(r'return "([A-Z]\w+)"', categorizer)
    # CheckWire visits definitions, fields, enum cases, globals, static fields
    # and parameters. FunctionTarget uses global, init, getter/setter, method.
    expected = (
        "Extension",
        "Type",
        "MemberVariable",
        "EnumConstructor",
        "GlobalVariable",
        "MemberVariable",
        "Parameter",
        "GlobalFunction",
        "Init",
        "MemberProperty",
        "MemberFunction",
    )
    emitted = wire_sites + function_sites
    if len(emitted) != len(expected):
        raise ValueError("review CHIR annotation dispatch shape")
    check = body(LATE, "Check")
    lowering = body("ArenaAST2CHIR", "SetAnnotationTargets")
    collapsed = (
        "allowed.isEmpty() ||" in check
        and "anno.args.isEmpty()" in lowering
        and "StoreDeclarationIds(vars.toArray())" in lowering
    )
    site, mask, explicit = z.Int("site"), z.BitVec("mask", 10), z.Bool("explicit")
    declared = (mask & (z.BitVecVal(1, 10) << z.Int2BV(site, 10))) != 0
    slot = z.Int("dispatchSlot")
    actual_site = z.Or(
        *[
            z.And(slot == i, z.Extract(TARGETS.index(name), TARGETS.index(name), mask) == 1)
            for i, name in enumerate(emitted)
            if name in TARGETS
        ]
    )
    decision = z.Or(
        z.Not(explicit),
        z.And(collapsed, mask == 0),
        z.And("allowed.contains(target)" in check, actual_site),
    )
    diff(
        CUSTOM + " L212-265,310",
        loc(LATE, "Check", "if (allowed.")
        + " + "
        + loc("ArenaAST2CHIR", "SetAnnotationTargets", "StoreDeclarationIds(vars.toArray())"),
        "target membership, explicit [] collapses to unrestricted when empty",
        z.Or(z.Not(explicit), declared),
        decision,
        z.Or(*[z.And(slot == i, site == TARGETS.index(kind)) for i, kind in enumerate(expected)]),
        "empty-target wrong-target param-global",
    )


def matching_paths(s, diff):
    """Derive inclusion checks for the main accept/reject paths from the source."""
    body, loc = s.body, s.loc
    # Call-expression filters are the conjunction of the base check and
    # every argument check. One bad argument is enough to refute this gate.
    base, arg, tail = z.Bools("calleeConstant headConstant restConstant")
    call = body(CE, "ChkCallExpr")
    diff(
        EXPR + " L178,202",
        loc(CE, "ChkCallExpr", "func ChkCallExpr"),
        "callee and argument traversal",
        z.And(base, arg, tail),
        z.And(
            z.Or(base, "!ChkExpr(callExpr.baseFunc" not in call),
            z.Or(arg, "ChkOptionalExpr(arg.expr" not in call),
            z.Or(tail, "for (arg in callExpr.args)" not in call),
        ),
        probes="runtime-const nonconst-init",
    )
    # Check the syntactic expression dispatch independently of the body
    # predicates above. Children, result types and context are legal here.
    table = body(CE, "ChkExpr")
    handled = set(re.findall(r"case ASTKind\.(\w+) =>", table))
    for form in ("IF_EXPR", "MATCH_EXPR", "TRY_EXPR", "THROW_EXPR", "RETURN_EXPR", "IS_EXPR", "AS_EXPR"):
        diff(
            EXPR + " L190",
            loc(CE, "ChkExpr", "match (expr.astKind)"),
            "control form " + form,
            True,
            form in handled,
        )
    for form in ("WHILE_EXPR", "FOR_IN_EXPR", "SPAWN_EXPR"):
        diff(
            EXPR + " L157-202",
            loc(CE, "ChkExpr", "match (expr.astKind)"),
            "unlisted form " + form,
            False,
            form in handled,
        )
    # Class/struct conflicts are parsed before ConstEvaluationChecker runs.
    for rule, modifier in [("ClassBodyFuncRule", "OPEN"), ("StructBodyFuncRule", "MUT")]:
        text = body("ParseModifiersRules", rule)
        banned = re.search(r"TokenKind.CONST\) \{ return \[(.*?)\]", text)
        diff(
            FN + " L267",
            loc("ParseModifiersRules", rule, "TokenKind.CONST"),
            "const conflict with " + modifier,
            False,
            not (banned and "TokenKind." + modifier in banned[1]),
        )
    ctor, is_class, abstract, opened, sealed = z.Bools("hasConstInit class abstract open sealed")
    parse = body("ParseDecl", "CheckAnnotationAnno")
    chk = body("TypeCheckClassLike", "TypeCheckClassLikeCheckAnnotationHasConstInit")
    diff(
        CUSTOM + " L79-85",
        loc("ParseDecl", "CheckAnnotationAnno", "func CheckAnnotationAnno")
        + " + "
        + loc(
            "TypeCheckClassLike",
            "TypeCheckClassLikeCheckAnnotationHasConstInit",
            "func TypeCheckClassLikeCheckAnnotationHasConstInit",
        ),
        "definition restrictions",
        z.And(is_class, ctor, z.Not(z.Or(abstract, opened, sealed))),
        z.Not(
            z.Or(
                z.And(z.Not(is_class), "decl.astKind != ASTKind.CLASS_DECL" in parse),
                z.And(z.Not(ctor), "IsInstanceConstructor(decl) && decl.IsConst()" in chk),
                z.And(abstract, "TokenKind.ABSTRACT" in parse),
                z.And(opened, "TokenKind.OPEN" in parse),
                z.And(sealed, "TokenKind.SEALED" in parse),
            )
        ),
        probes="bad-builtin no-ctor",
    )
    provided, many, named, typed, const = z.Bools("provided multiple named kindArray constElements")
    meta = body(ANN, "CheckAnnotationDecl")
    diff(
        CUSTOM + " L212-218",
        loc(ANN, "CheckAnnotationDecl", "func CheckAnnotationDecl"),
        "target argument shape and element validation on array literals",
        z.Implies(provided, z.And(z.Not(many), named, typed, const)),
        z.If(
            provided,
            z.Not(
                z.Or(
                    z.And(many, "annotation.args.size > 1" in meta),
                    z.And(z.Not(named), 'arg.name.Val() != "target"' in meta),
                    z.And(z.Not(typed), '"AnnotationKind"' in meta and "CheckCallArgFromContext" in meta),
                    z.And(z.Not(const), "ChkExprChildren(arrayLit.children" in body(CE, "ChkAnnotations")),
                )
            ),
            "annotation.args.isEmpty()" in meta,
        ),
        probes="bad-target-kind",
    )
    # Link the effective strategy to the actual BCHIR wire codes.
    b = "BCHIRInterpreter"
    codes = dict(re.findall(r"case (\d+) => OverflowStrategy\.(\w+)", body(b, "OverflowStrategyFromCell")))
    overflow = z.Bool("overflow")
    for number, mode in [("2", "WRAPPING"), ("3", "THROWING"), ("4", "SATURATING")]:
        fires = z.And(
            overflow,
            codes.get(number) == "THROWING",
            "overflow && strategy == OverflowStrategy.THROWING" in body(b, "PushIfNotOverflow"),
            "DispatchOrRaiseOverflow(" in body(b, "PushIfNotOverflow"),
        )
        diff(
            "Ch4 §Arithmetic Expressions L2522-2529,2600",
            loc(b, "OverflowStrategyFromCell", "case " + number),
            mode + " overflow path",
            z.Or(z.Not(overflow), mode != "THROWING"),
            z.Not(fires),
            probes="overflow",
        )
    check_zero = body(b, "BinRegOpInt").split("&& rhs == 0")[0]
    for code in ("DIV", "MOD", "DIV_EXC", "MOD_EXC"):
        zero = z.Bool("zeroDivisor")
        handles = bool(re.search(r"OpCode\.BIN_" + code + r"\b", check_zero)) and "&& rhs == 0" in body(
            b, "BinRegOpInt"
        )
        diff(
            "Ch16 §Const Contexts L210, Ch4 §Arithmetic Expressions L2349",
            loc(b, "BinRegOpInt", "func BinRegOpInt"),
            "uncaught zero divisor " + code,
            z.Not(zero),
            z.Not(z.And(zero, handles)),
            probes="zero",
        )


def audit(root):
    sources = Sources(root)
    results = Comparison()
    matching_paths(sources, results.check)
    const_rules(sources, results.check)
    annotation_rules(sources, results.check)
    print(f"[source] {results.findings} non-blocking findings in {results.count} projections")
