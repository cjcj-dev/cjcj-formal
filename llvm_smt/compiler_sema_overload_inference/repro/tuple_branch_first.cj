// F3: a branching element followed by another element.
interface I<T> {}
class C <: I<Int64> & I<String> {}
func f<T, U>(t: (I<T>, U), k: T): String { "ok" }
main() { println(f((C(), true), "k")) }
