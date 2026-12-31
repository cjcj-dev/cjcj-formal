@C[align: 16]
struct Aligned { var x: UInt8 = 7 }
@C
struct Wrapped { var a: UInt8 = 1; var b: Aligned = Aligned() }
foreign func nestedProbe(x: Wrapped): Wrapped
main(): Int64 {
    let w = unsafe { nestedProbe(Wrapped()) }
    return Int64(w.b.x)
}
