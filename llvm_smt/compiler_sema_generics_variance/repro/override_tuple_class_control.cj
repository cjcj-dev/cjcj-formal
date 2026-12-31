// Control for F1: the same program with a class S prints 7.
interface I { func n(): Int64 }
class S <: I { let a: Int64 = 7
    let b: Int64 = 8
    public func n(): Int64 { a } }
open class P { public open func f<T>(x: T): (I, I) where T <: I { return (x, x) } }
class C <: P { public override func f<T>(x: T): (T, T) where T <: I { return (x, x) } }
main(): Int64 { let p: P = C()
    let r = p.f<S>(S())
    println(r[0].n())
    return 0 }
