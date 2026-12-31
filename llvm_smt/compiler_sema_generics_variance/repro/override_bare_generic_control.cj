// Control for F1: a bare T over I must be rejected by CheckReturnOverrideByGeneric.
interface I { func n(): Int64 }
open class P { public open func f<T>(x: T): I where T <: I { return x } }
class C <: P { public override func f<T>(x: T): T where T <: I { return x } }
main(): Int64 { return 0 }
