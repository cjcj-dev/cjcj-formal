interface I {}
class Box<A, B> where B <: I {}
func f(a: Box<Int64, Int64>) { a }
