import std.sync.*
func contender(m: Mutex): Bool {
    let f = spawn {
        let won = m.tryLock()
        if (won) { m.unlock() }
        won
    }
    f.get()
}
func inner(m: Mutex): Bool {
    synchronized(m) { return contender(m) }
}
func worker(m: Mutex, fail: Bool): Int64 {
    synchronized(m) {
        println("OBS inner=${inner(m)}")
        try {
            synchronized(m) { throw IllegalArgumentException("inner") }
        } catch (_: IllegalArgumentException) {
            println("OBS outer=${contender(m)}")
        }
        synchronized(m) {
            if (fail) { throw IllegalArgumentException("worker") }
            return 42
        }
    }
}
func trial(fail: Bool) {
    let m = Mutex()
    println("OBS alone=${inner(m)}")
    let f = spawn { worker(m, fail) }
    for (_ in 0..2) {
        try { println("OBS value=${f.get()}") }
        catch (e: IllegalArgumentException) { println("OBS error=" + e.message) }
    }
    println("OBS free=${contender(m)}")
}
main() {
    trial(false)
    trial(true)
}
