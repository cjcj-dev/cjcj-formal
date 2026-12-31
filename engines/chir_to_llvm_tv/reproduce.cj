package reproduce
import tv.leftU

func show(count: UInt8): Unit {
    try {
        println(leftU(0, count))
    } catch (e: ArithmeticException) {
        println(e.message)
    }
}

main() {
    show(31)
    show(32)
    show(127)
    show(128)
    show(255)
}
