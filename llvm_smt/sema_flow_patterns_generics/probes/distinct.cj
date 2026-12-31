interface I {}
class Box<A, B> where B <: I {}
func f(a: Box<Bool, Int64>) { a }
