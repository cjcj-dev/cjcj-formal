// Included in CjmpInitializationTest so it uses the same parser and diagnostic sink.
    @TestCase
    public func formalConstructorObligations(): Unit {
        for (ordinary in 0..4) {
            for (exempt in 0..4) {
                var src = "package mp\npublic common class A {\npublic common init() {}\n"
                for (i in 0..ordinary) { src += "public var x${i}: Int64\n" }
                for (i in 0..exempt) { src += "public common var y${i}: Int64\n" }
                @Assert(checkUninitFieldErrors(src + "}\n") > 0, ordinary > 0)
            }
        }
    }
