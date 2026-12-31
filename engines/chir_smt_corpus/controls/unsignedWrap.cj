public func unsignedWrap(x: UInt64): Int64 {
    if (x == 0u64) { return Int64(x - 1u64) }
    return 0
}

main(): Int64 { 0 }
