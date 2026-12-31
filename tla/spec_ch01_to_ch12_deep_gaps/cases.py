"""Each isolated translation unit has one targeted question. None means accept."""
CASES = {
    "shift_bound": ("shift", "main() { println(1i8 << 8u64) }"),
    "shift_negative": ("shift", "main() { println(1u8 >> (-1i64)) }"),
    "shift_wrap": ("shift", "@OverflowWrapping\nmain() { println(1i8 << 256i64) }"),
    "constant_overflow": ("overflow", "main() { println(127i8 + 1i8) }"),
    "mut_escape": ("cannot be used as an expression", "struct S { mut func f(): S { this } }"),
    "mut_capture": ("captur", """struct S {
    var n = 0
    mut func f(): Int64 { let g = { => n }; g() }
}"""),
    "mut_method": ("captur", """struct S {
    func read(): Int64 { 1 }
    mut func f(): Int64 { let g = { => read() }; g() }
}"""),
    "setter_capture": ("captur", """struct S {
    var n = 0
    mut prop p: Int64 {
        get() { n }
        set(v) { let g = { => this.n }; n = g() + v }
    }
}"""),
    "setter_implicit": ("captur", """struct S {
    var n = 0
    mut prop p: Int64 {
        get() { n }
        set(v) { let g = { => n }; n = g() + v }
    }
}"""),
    "prop_split": ("no modifier before setter", """class A {
    public mut prop p: Int64 {
        get() { 1 }
        private set(v) {}
    }
}"""),
    "prop_private": ("access field", """class A {
    private mut prop p: Int64 { get() { 1 } set(v) {} }
}
main() { A().p = 2 }"""),
    "index_private_write": ("cannot assign to this subscript", """class A {
    public operator func [](i: Int64): Int64 { i }
    private operator func [](i: Int64, value!: Int64): Unit {}
}
main() { A()[0] = 1 }"""),
    "index_private_read": ("invalid subscript operator", """class A {
    private operator func [](i: Int64): Int64 { i }
    public operator func [](i: Int64, value!: Int64): Unit {}
}
main() { println(A()[0]) }"""),
    "index_narrow": ("at least as visible", """open class A {
    public open operator func [](i: Int64, value!: Int64): Unit {}
}
class B <: A {
    internal override operator func [](i: Int64, value!: Int64): Unit {}
}"""),
    "index_default": ("optional parameter", """class A {
    operator func [](i: Int64, value!: Int64 = 0): Unit {}
}"""),
    "index_result": ("Unit", """class A {
    operator func [](i: Int64, value!: Int64): Int64 { i + value }
}"""),
    "index_only": (None, """class Write {
    public operator func [](i: Int64, value!: Int64): Unit {}
}
class Read { public operator func [](i: Int64): Int64 { i } }
main() { Write()[1] = Read()[2] }"""),
    "varray_length": ("mismatched types", """func take(a: VArray<Int64, $2>) {}
main() { let a: VArray<Int64, $3> = [1, 2, 3]; take(a) }"""),
    "varray_nested": ("assign", """main() {
    var a: VArray<VArray<Int64, $2>, $2> = [[1, 2], [3, 4]]
    a[0][0] = 5
}"""),
    "varray_pattern": ("tuple", """main() {
    let a: VArray<Int64, $2> = [1, 2]
    let (x, y) = a
    println(x + y)
}"""),
    "varray_equality": ("==", """main() {
    let a: VArray<Int64, $2> = [1, 2]
    println(a == a)
}"""),
    "tuple_function": ("==", """main() {
    let t = (1, (true, { => 0 }))
    println(t == t)
}"""),
    "tuple_arity": ("tuple", """main() {
    match ((1, (2, 3))) { case (_, (_, _, _)) => 1; case _ => 0 }
}"""),
    "tuple_constant": ("Bool", """main() {
    match ((1, (2, true))) { case (_, (_, 1)) => 1; case _ => 0 }
}"""),
    "spawn_var": ("captur", """main() {
    var i = 0
    let f = spawn { i }
    println(f.get())
}"""),
    "index_mixed": (None, """class Read {
    public operator func [](i: Int64): Int64 { i }
    private operator func [](i: Int64, value!: Int64): Unit {}
}
class Write {
    private operator func [](i: Int64): Int64 { i }
    public operator func [](i: Int64, value!: Int64): Unit {}
}
main() { Write()[1] = Read()[2] }"""),
    "varray_bound": ("bound", """main() {
    let a: VArray<Int64, $2> = [3, 4]
    println(a[2])
}"""),
    "varray_element": ("mismatched types", """func take(a: VArray<Int32, $2>) {}
main() { let a: VArray<Int64, $2> = [1, 2]; take(a) }"""),
    "mut_local": ("captur", """struct S {
    var n = 0
    mut func f(): Int64 {
        func g(): Int64 { n }
        g()
    }
}"""),
    "setter_escape": ("expression", """struct S {
    var n = 0
    mut prop p: Int64 {
        get() { n }
        set(v) { let self = this; n = self.n + v }
    }
}"""),
    "tuple_enum": ("enum pattern is not matched", """enum A { Red | Blue }
enum B { Yellow | Green }
func f(t: (Int64, A)): Int64 {
    match (t) { case (_, B.Yellow) => 1; case _ => 0 }
}"""),
    "extension_capture": ("captur", """struct S { var n = 0 }
extend S {
    mut func f(): Int64 { let g = { => n }; g() }
}"""),
    "extension_shadow": (None, """struct S { var n = 0 }
extend S {
    mut func f(): Int64 {
        let n = this.n
        let g = { => n }
        this.n += 1
        g()
    }
}"""),
    "extension_private": ("access", """struct S { var n = 0 }
extend S { private prop p: Int64 { get() { n } } }
main() { println(S().p) }"""),
    "tuple_widen": (None, """open class A {}
class B <: A {}
func take(t: (A, (A, Bool))): Bool {
    match (t) { case (_, (_, b)) => b }
}
main() { let t = (B(), (B(), true)); println(take(t)) }"""),
}
