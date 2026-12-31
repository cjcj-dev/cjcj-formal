// F3: f(Option<Base>) must not count as overriding f(Option<Derived>). Expect a sema rejection.
open class Base {}
class Derived <: Base {}
open class P { public open func f(x: Option<Derived>): Int64 { return 1 } }
class C <: P { public override func f(x: Option<Base>): Int64 { return 2 } }
main(): Int64 { let p: P = C()
    println(p.f(Some(Derived())))
    return 0 }
