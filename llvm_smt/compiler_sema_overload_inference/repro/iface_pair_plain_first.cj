// F1: the same program with the two interface declarations swapped is rejected.
interface P { func f(x: Int64): String }
interface G { func f<T>(x: T): String }
interface J <: G & P {}
class C <: J {
    public func f<T>(x: T): String { "generic" }
    public func f(x: Int64): String { "Int64" }
}
main() {
    let j: J = C()
    println(j.f(1))
}
