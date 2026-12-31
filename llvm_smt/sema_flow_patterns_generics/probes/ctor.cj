open class Base { init(k: Int64) {} }
class Sub <: Base {
    let n: Int64
    init(flag: Bool) {
        super(1)
        if (flag) { return }
        n = 1
    }
}
