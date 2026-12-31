public func unwrapNone(x: ?Int64): Int64 {
    if (x.isNone()) { return x.getOrThrow() }
    return 0
}

main(): Int64 { 0 }
