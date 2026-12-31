// F2: (T, T) <: (I, I) inside a generic body. Expect 7, or a sema rejection.
interface I { func n(): Int64 }
struct S <: I { let a: Int64 = 7
    let b: Int64 = 8
    public func n(): Int64 { a } }
func g<T>(x: (T, T)): (I, I) where T <: I { return x }
main(): Int64 { println(g<S>((S(), S()))[0].n())
    return 0 }
