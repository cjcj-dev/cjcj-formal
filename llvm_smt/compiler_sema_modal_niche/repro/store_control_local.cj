class C { var x: Int64 = 0 }
var g: C = C()
func f(p: C @local!): Unit { g = p }
main(): Int64 { 0 }
