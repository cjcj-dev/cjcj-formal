const func folded(x: Int64): Float32 { Float32(x) }
const f = folded(18014399583223809)
func direct(x: Int64): Float32 { Float32(x) }
main() {
    println(f.toBits())
    println(direct(18014399583223809).toBits())
}
