interface J {}
interface I {}
struct T <: J { let n: Int64; exclave init(this @local!, n: Int64) { this.n = n } }
struct S <: I { let j: J; exclave init(this @local!, j: J @local!) { this.j = j } }
main(): Int64 { 0 }
struct H {
    var f: I
    exclave init(this @local!, i: I @local!) { f = i }
    mut func put<T>(this @local!, s: T @local!): Unit where T <: I { f = s }
}
