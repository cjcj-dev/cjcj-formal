class Meter {
    var n = 0
    mut prop p: Int64 {
        get() { print("G"); n }
        set(v) { print("S"); n = v }
    }
    operator func [](i: Int64): Int64 { print("G"); n + i }
    operator func [](i: Int64, value!: Int64): Unit { print("S"); n = value + i }
}
func base(): Meter { print("B"); Meter() }
func index(): Int64 { print("I"); 0 }
func value(): Int64 { print("V"); 3 }
func abortValue(): Int64 { print("V"); throw Exception("stop") }
main() {
    base()[index()] = value()
    println(".")
    base()[index()] += value()
    println(".")
    base().p = value()
    println(".")
    base().p += value()
    println(".")
    let a = [1]
    a[index()] = value()
    println(".")
    a[index()] += value()
    println(".")
    try { base()[index()] = abortValue() } catch (_: Exception) { println("!") }
    let some: ?Meter = Meter()
    try { some?[index()] = abortValue() } catch (_: Exception) { println("!") }
    let none: ?Meter = None
    none?[index()] = abortValue()
    println(".")
    var xs: VArray<Int64, $2> = [0, 0]
    xs[index()] = value()
    println(".")
    xs[index()] += value()
    println(".")
    base().n = value()
    println(".")
}
