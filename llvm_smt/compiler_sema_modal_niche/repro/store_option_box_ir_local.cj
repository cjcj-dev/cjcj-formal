interface J {}
interface I {}
struct T <: J { let n: Int64; exclave init(this @local!, n: Int64) { this.n = n } }
struct S <: I { let j: J; exclave init(this @local!, j: J @local!) { this.j = j } }
struct H {
    var f: ?I
    exclave init(this @local!) { f = None }
    mut func put(this @local!, s: S @local!): Unit { f = s }
}
func run(): Bool {
    var h: H @local! = H()
    let t: T @local! = T(5)
    let j: J @local! = t
    let s: S @local! = S(j)
    h.put(s)
    match (h.f) { case Some(_) => true case None => false }
}
main(): Int64 { if (run()) { 0 } else { 1 } }
