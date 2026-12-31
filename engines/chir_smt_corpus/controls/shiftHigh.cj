public func shiftHigh(x: Int64, n: Int64): Int64 {
    if (n >= 0 && n <= 64) { return x << n }
    return 0
}

main(): Int64 { 0 }
