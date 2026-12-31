class Handle <: Resource {
    var done = false
    let name: String
    let fails: Bool
    init(name: String, bad: Bool, fails: Bool, closed: Bool) {
        done = closed
        print(name)
        if (bad) { throw Exception("A" + name) }
        this.name = name
        this.fails = fails
    }
    public func isClosed(): Bool { done }
    public func close(): Unit {
        done = true
        print("-" + name)
        if (fails) { throw Exception("C" + name) }
    }
}
func trial(a: Int64, mask: Int64, bad: Bool, skip: Int64) {
    try (x = Handle("1", a == 1, (mask & 1) != 0, skip == 1),
         y = Handle("2", a == 2, (mask & 2) != 0, skip == 2),
         z = Handle("3", a == 3, (mask & 4) != 0, skip == 3)) {
        print("B")
        if (bad) { throw Exception("B") }
    } catch (e: Exception) {
        print("!" + e.message)
    } finally { println(".") }
}
main() {
    for (a in 0..4) {
        for (mask in 0..8) {
            for (skip in 0..4) {
                trial(a, mask, false, skip)
                trial(a, mask, true, skip)
            }
        }
    }
}
