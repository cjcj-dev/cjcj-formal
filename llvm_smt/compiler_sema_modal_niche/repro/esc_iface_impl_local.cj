class C { var x: Int64 = 0 }
interface J {}
interface I {}
struct S <: I { let j: J; exclave init(this @local!, j: J @local!) { this.j = j } }
func use(f: () -> Unit): Unit { f() }
func id<T>(x: T): T { x }
interface Sink { func take(c: C @local?): Unit }
main(): Int64 { 0 }
var g: C = C()
class K <: Sink { public func take(c: C @local?): Unit { g = c } }
