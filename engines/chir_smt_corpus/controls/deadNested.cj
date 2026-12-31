public func deadNested(x: UInt32): Int64 {
    if (x >= 12) { if (x == 11) { return 1 } }
    return 0
}

main(): Int64 { 0 }
