interface J {}
interface I {}
struct T <: J { let n: Int64; exclave init(this @local!, n: Int64) { this.n = n } }
struct S <: I { let j: J; exclave init(this @local!, j: J @local!) { this.j = j } }
main(): Int64 { 0 }
func inner(): Unit {
    let t: T @local! = T(5)
    let j: J @local! = t
    let s: S @local! = S(j)
    let o: ?I @local! = s
}
