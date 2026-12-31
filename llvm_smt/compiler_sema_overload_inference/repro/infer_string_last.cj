// F2: I<Int64> and I<String> are incomparable; one is still inferred.
interface I<T> {}
class C <: I<Int64> & I<String> {}
func pick<T>(x: I<T>): Option<T> { None }
main() {
    var r = pick(C())
    r = Some("text")
    println("T = String")
}
