public func test(x: Int64, y: Int64, a: Array<Int64>, o: ?Int64): Int64 {
    if (x == 2 && y < x) { return a[y] }
    if (y == 0) { return o.getOrThrow() }
    return (x << y) + x / y
}
public func other(x: UInt32): UInt32 {
    match (x) {
        case 0 => 3
        case 2 => 1
        case 4 => 5
        case _ => x - 8
    }
}
