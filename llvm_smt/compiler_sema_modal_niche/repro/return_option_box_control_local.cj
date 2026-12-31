class C { var x: Int64 = 0 }
interface I {}
struct S <: I { let c: C; init(c: C) { this.c = c } }
func back(s: S @local!): ?I @local! { s }
main(): Int64 { 0 }
