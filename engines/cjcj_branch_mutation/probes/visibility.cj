    @TestCase
    func formalExtensionLattice(): Unit {
        let attrs = [Attribute.PRIVATE, Attribute.INTERNAL, Attribute.PROTECTED, Attribute.PUBLIC]
        let tm = TypeManager()
        let sm = SourceManager()
        let id = sm.AddSource("vis.cj", "extend T { public func f(): U }\n")
        let base = StructDecl()
        base.identifier = SrcIdentifier("T")
        base.EnableAttr(Attribute.PUBLIC)
        let t = tm.GetStructTy(base, [])
        base.SetTy(t)
        for (m in 0..4) {
            for (r in 0..4) {
                let diag = DiagnosticEngine()
                diag.SetSourceManager(sm)
                let d = ClassDecl()
                d.identifier = SrcIdentifier("U", "U", Position(id, 1, 29), Position(id, 1, 30), false)
                d.begin = Position(id, 1, 29)
                d.end = Position(id, 1, 30)
                d.EnableAttr(attrs[r])
                let ty = tm.GetClassTy(d, [])
                d.SetTy(ty)
                let ed = ExtendDecl()
                ed.EnableAttr(Attribute.PUBLIC)
                ed.SetTy(t)
                ed.members.add(makeFunc("f", id, 1, None, ty, attrs[m]))
                CheckNominalDeclAccessLevelValidity(ed, diag)
                @Assert(diag.GetErrorCount(), if (m >= 2 && r < m) { 1u64 } else { 0u64 })
            }
        }
    }
