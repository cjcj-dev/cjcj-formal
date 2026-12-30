// IntNative is 32-bit on wasm32. Every line must print "exception".
// Constants only meet after CHIR inlining, past the source-level diagnosis.
func addN(x: IntNative, y: IntNative): IntNative { x + y }
func mulN(x: IntNative, y: IntNative): IntNative { x * y }
func castN(x: Int64): IntNative { IntNative(x) }
func shiftN(x: IntNative, y: Int64): IntNative { x << y }
func addU(x: UIntNative, y: UIntNative): UIntNative { x + y }
func add(): Int64 { Int64(addN(2147483647, 1)) }
func mul(): Int64 { Int64(mulN(65536, 65536)) }
func cast(): Int64 { Int64(castN(5000000000)) }
func shift(): Int64 { Int64(shiftN(1, 40)) }
func addu(): Int64 { Int64(addU(4294967295, 1)) }
func show(name: String, f: () -> Int64): Unit {
    try { println("${name}: value ${f()}") } catch (e: Exception) { println("${name}: exception") }
}
main(): Int64 {
    show("add", add)
    show("mul", mul)
    show("cast", cast)
    show("shift", shift)
    show("addu", addu)
    return 0
}
