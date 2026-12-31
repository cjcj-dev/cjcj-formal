class C { var x: Int64 = 0 }
interface I {}
struct S <: I { let c: C; init(c: C) { this.c = c } }
class H { var f: I = S(C()) }
func put(h: H @local!, s: S @local!): Unit { h.f = s }
main(): Int64 { 0 }
