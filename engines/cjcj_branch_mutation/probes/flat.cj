    @TestCase
    public func formalLoopFlags(): Unit {
        for (skip in [false, true]) {
            for (constant in [false, true]) {
                let f = Phase5BFixture()
                let (fn, block) = f.Define("loop", parameters: [
                    f.c.GetRefTy(f.c.GetInt64Ty()), f.c.GetRefTy(f.c.GetBoolTy())])
                if (skip) { fn.EnableAttr(Attribute.SKIP_ANALYSIS) }
                if (constant) { fn.EnableAttr(Attribute.CONST) }
                let groups = Array<OptGroup>(3, { _ => fn.Group() })
                block.emit.CreateForInClosedRange(f.c.GetUnitTy(), fn.Param(0), fn.Param(1),
                    groups.map({ g => g.id }), block.id)
                for (g in groups) { f.Exit(g.Block()) }
                f.Exit(block)
                let arena = f.Finish()
                let body = Phase5BBody(arena, fn)
                let before = body.BlockCount()
                ArenaFlatForIn().RunOnFunc(body)
                @Assert(body.BlockCount(), before + (if (skip) { 0u32 } else { 2u32 }))
                if (!skip) {
                    let test = body.ReadBlock(before + 1)
                    @Expect((body.ReadValue(test.value).attrBits & ArenaAttr(Attribute.CONST)) != 0, constant)
                    @Expect(body.ValueAnnotations(test.value).len, 1u32)
                    @Expect(body.ReadValue(body.ReadExpr(test.firstExpr).result).typeId, f.c.GetBoolTy())
                }
            }
        }
    }
