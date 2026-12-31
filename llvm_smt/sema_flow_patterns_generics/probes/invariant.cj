open class A {}
class B <: A {}
class Box<T> {}
func cast(b: Box<B>): Box<A> { b }
