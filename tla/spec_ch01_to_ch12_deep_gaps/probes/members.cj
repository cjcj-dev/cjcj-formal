open class Base {
    public var n = 0
    public open mut prop p: Int64 {
        get() { print("G"); n }
        set(v) { print("S"); n = v }
    }
    public open operator func [](i: Int64): Int64 { print("I"); n + i }
    public open operator func [](i: Int64, value!: Int64): Unit { print("W"); n = value + i }
}
class Read <: Base {
    public override mut prop p: Int64 { get() { print("g"); n + 10 } }
    public override operator func [](i: Int64): Int64 { print("i"); n + i + 10 }
}
class Write <: Base {
    public override mut prop p: Int64 { set(v) { print("s"); n = v + 20 } }
    public override operator func [](i: Int64, value!: Int64): Unit { print("w"); n = value + i + 20 }
}
func viaBase(b: Base) {
    b.p = 3
    println(b.p)
    b[1] = 3
    println(b[2])
}
struct Counter {
    var n = 0
    mut prop p: Int64 {
        get() { n }
        set(v) { this.n = v }
    }
    mut func bump(): Int64 {
        this.n += 1
        let snapshot = n
        let read = { => snapshot }
        p += 1
        read()
    }
}
main() {
    viaBase(Read())
    viaBase(Write())
    var b = Counter()
    println(b.bump())
    println(b.n)
}
