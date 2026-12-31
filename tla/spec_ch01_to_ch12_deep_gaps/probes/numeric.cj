@OverflowWrapping
func wrap(x: Int8, y: Int8, a: UInt8) {
    var n = x
    n *= y
    n += y
    println(n)
    println(x / y)
    println(x % y)
    println(-x)
    println(a + 1)
}
@OverflowSaturating
func sat(x: Int8, y: Int8) {
    println(x / y)
    println(x % y)
}
func checked(x: Int8, y: Int8) {
    try { println(x / y) } catch (_: OverflowException) { println("overflow") }
    println(x % y)
}
@OverflowWrapping
func shift(x: Int8, u: UInt8, k: Int64) {
    try { println(x >> k) } catch (_: Exception) { println("invalid") }
    try { println(u >> k) } catch (_: Exception) { println("invalid") }
    try { println(x << k) } catch (_: Exception) { println("invalid") }
}
main() {
    wrap(-128, -1, 255)
    sat(-128, -1)
    checked(-128, -1)
    for (k in [-256, -1, 0, 1, 7, 8, 9, 256, 4294967296]) {
        shift(-65, 191, k)
    }
}
