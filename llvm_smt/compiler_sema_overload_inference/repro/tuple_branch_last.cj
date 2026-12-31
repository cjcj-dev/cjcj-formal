// Control for F3: the branching element is last.
interface I<T> {}
class C <: I<Int64> & I<String> {}
func f<T, U>(t: (U, I<T>), k: T): String { "ok" }
main() { println(f((true, C()), "k")) }
