// Control for F1: the generic method is declared first. Prints Int64.
interface G { func f<T>(x: T): String }
interface P { func f(x: Int64): String }
interface J <: G & P {}
class C <: J {
    public func f<T>(x: T): String { "generic" }
    public func f(x: Int64): String { "Int64" }
}
main() {
    let j: J = C()
    println(j.f(1))
}
