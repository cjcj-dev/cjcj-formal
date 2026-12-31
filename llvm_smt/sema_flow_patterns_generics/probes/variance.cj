open class A {}
class B <: A {}
func cast(f: (A) -> B): (B) -> A { f }
