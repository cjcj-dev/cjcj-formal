import cjcj::ast.*
main() {
    let expr = MacroExpandExpr()
    expr.invocation.macroCallDiagInfo.fullName = "IfAvailable"
    expr.invocation.nodes.add(FuncArg())
    try {
        let _ = expr.GetLambda(0)
        println("safe")
    } catch (e: Exception) {
        println(e.toString())
    }
}
