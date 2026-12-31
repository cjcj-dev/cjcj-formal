enum E { | A | A(Int64) | B }
func f(e: E): Int64 { match (e) { case A => 1 case B => 2 } }
main(): Int64 { f(A(3)) }
