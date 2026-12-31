package cjcj::sema

import std.unittest.*
import std.unittest.testmacro.*
import cjcj::ast.*
import cjcj::basic.{DiagnosticEngine, Position, SourceManager}

@Test
class ConstContract {
    private func errors(constant: Bool, mutable: Bool, imported: Bool, refConst: Bool, enumCase: Bool): UInt64 {
        let pkg = Package("probe")
        let file = File()
        pkg.files.add(file)
        file.curPackage = pkg
        let target = VarDecl()
        target.isConst = refConst
        if (enumCase) { target.EnableAttr(Attribute.ENUM_CONSTRUCTOR) }
        let ref = RefExpr()
        ref.SetTarget(Some(target))
        let vd = VarDecl()
        let sm = SourceManager()
        let id = sm.AddSource("probe.cj", "subject = rhs\n")
        vd.begin = Position(id, 1, 1)
        vd.end = Position(id, 1, 8)
        vd.identifier = SrcIdentifier("subject", "subject", vd.begin, vd.end, false)
        ref.begin = Position(id, 1, 11)
        ref.end = Position(id, 1, 14)
        vd.isConst = constant
        vd.isVar = mutable
        if (imported) { vd.EnableAttr(Attribute.IMPORTED) }
        vd.initializer = Some(ref)
        file.decls.add(vd)
        let diag = DiagnosticEngine()
        diag.SetSourceManager(sm)
        ConstEvaluationChecker(diag).Check(pkg)
        return diag.GetErrorCount()
    }

    @TestCase
    func rejectsRuntimeReferenceInConstant(): Unit {
        @Expect(errors(true, false, false, false, false), 1u64)
        @Expect(errors(true, false, false, true, false), 0u64)
    }

    @TestCase
    func formalConstTruthTable(): Unit {
        let bits = [false, true]
        for (c in bits) {
            for (m in bits) {
                for (i in bits) {
                    for (r in bits) {
                        for (e in bits) {
                            let invalid = c && !i && (m || !(e || r))
                            let expected = if (invalid) { 1u64 } else { 0u64 }
                            @Assert(errors(c, m, i, r, e), expected)
                        }
                    }
                }
            }
        }
    }
}
