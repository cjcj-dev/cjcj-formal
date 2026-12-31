// F2: the same program with the interfaces swapped.
interface I<T> {}
class C <: I<String> & I<Int64> {}
func pick<T>(x: I<T>): Option<T> { None }
main() {
    var r = pick(C())
    r = Some("text")
    println("T = String")
}
