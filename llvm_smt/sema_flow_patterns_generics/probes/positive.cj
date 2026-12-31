open class Base { init() {} }
class Sub <: Base {
    let n: Int64
    init(flag: Bool) {
        if (flag) { n = 1 } else { n = 2 }
    }
}
