// F1: child returns (T, T) where the parent returns (I, I). Expect 7, or a sema rejection.
interface I { func n(): Int64 }
struct S <: I { let a: Int64 = 7
    let b: Int64 = 8
    public func n(): Int64 { a } }
open class P { public open func f<T>(x: T): (I, I) where T <: I { return (x, x) } }
class C <: P { public override func f<T>(x: T): (T, T) where T <: I { return (x, x) } }
main(): Int64 { let p: P = C()
    let r = p.f<S>(S())
    println(r[0].n())
    return 0 }
