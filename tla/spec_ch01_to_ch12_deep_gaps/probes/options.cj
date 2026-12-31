class Box {
    var cell = 4
    operator func [](i: Int64): Int64 { print("G"); cell + i }
    operator func [](i: Int64, value!: Int64): Unit { print("S"); cell = value + i }
}
class Root {
    func child(ok: Bool): ?Box {
        print("C")
        if (ok) { return Box() }
        return None
    }
}
func root(ok: Bool): ?Root {
    print("R")
    if (ok) { return Root() }
    return None
}
func tick(tag: String, n: Int64): Int64 { print(tag); n }
func other(ok: Bool): ?Int64 {
    print("O")
    if (ok) { return 6 }
    return None
}
func path(a: Bool, b: Bool, c: Bool) {
    println(root(a)?.child(b)?[tick("I", 1)] ?? other(c) ?? tick("F", 7))
    root(a)?.child(b)?[tick("I", 1)] = tick("V", 8)
    println(".")
}
main() {
    for (a in [false, true]) {
        for (b in [false, true]) {
            for (c in [false, true]) { path(a, b, c) }
        }
    }
}
