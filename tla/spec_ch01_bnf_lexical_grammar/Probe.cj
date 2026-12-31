// Link against the selected checkout's release libraries. One isolated parse per argument.
import cjcj::parse.*

func rootColumn(e: Expr): Int64 {
    if (let Some(b) <- (e as BinaryExpr)) { return Int64(b.operatorPos.column) }
    if (let Some(r) <- (e as RangeExpr)) { return Int64(r.rangePos.column) }
    if (let Some(a) <- (e as AssignExpr)) { return Int64(a.assignPos.column) }
    if (let Some(i) <- (e as IsExpr)) { return Int64(i.isPos.column) }
    if (let Some(a) <- (e as AsExpr)) { return Int64(a.asPos.column) }
    return 0
}

main(args: Array<String>) {
    for (arg in args) {
        let diag = DiagnosticEngine()
        let sm = SourceManager()
        let source = arg[1..]
        let p = Parser(source, diag, sm)
        let first = p.Peek()
        var result = "ok"
        if (arg[0] == b'i') {
            if (first.kind == TokenKind.IDENTIFIER || IsContextualKeyword(first.Value())) {
                result = first.Value()
            } else {
                result = "!"
            }
            p.Next()
        } else if (arg[0] == b'p') {
            p.ParseTopLevel()
        } else if (arg[0] == b'c') {
            p.ParsePattern()
        } else {
            let e = p.ParseExpr()
            if (arg[0] == b'r') { result = rootColumn(e).toString() }
            if (arg[0] == b'l') {
                if (e is LitConstExpr || e is StrInterpolationExpr) {
                    result = TokenKindValue(first.kind)
                } else {
                    result = "!"
                }
            }
            if (arg[0] == b'v') {
                if (let Some(lit) <- (e as LitConstExpr)) { result = lit.stringValue }
            }
        }
        let done = p.Peek().kind == TokenKind.END
        if (!done || diag.GetErrorCount() != 0) { result = "!" }
        println(">${result}")
    }
}
