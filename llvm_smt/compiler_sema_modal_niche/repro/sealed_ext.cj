sealed interface S {}
class A <: S {}
class B {}
extend B <: S {}
extend Int64 <: S {}
func f(e: S): Int64 { match (e) { case _: A => 1 case _: B => 2 } }
main(): Int64 { f(7) }
