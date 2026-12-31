public func safeGuards(a: Array<Int64>, i: Int64, x: ?Int64): Int64 {
    if (i >= 0 && i < a.size && x.isSome() && i < 64 && i != 0) { return ((a[i] >> i) / i) ^ x.getOrThrow() }
    return 0
}

main(): Int64 { 0 }
