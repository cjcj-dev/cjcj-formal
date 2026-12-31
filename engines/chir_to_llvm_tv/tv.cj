package tv

public struct Leaf {
    public let a: Int8
    public let b: Int64
    public let c: Int16
    public init(a: Int8, b: Int64, c: Int16) { this.a = a; this.b = b; this.c = c }
}
public struct Tree {
    public let tag: Int32
    public let leaf: Leaf
    public init(tag: Int32, leaf: Leaf) { this.tag = tag; this.leaf = leaf }
}
public enum Color { Red | Green | Blue | Gray }
public enum Token { Empty | Number(Int64) | Small(Int16) }

public func wide(x: Int8): Int64 { Int64(x) }
public func widenU(x: UInt16): UInt64 { UInt64(x) }
public func toUnsigned(x: Int8): UInt32 { UInt32(x) }
public func toSigned(x: UInt32): Int64 { Int64(x) }
public func reinterpret(x: UInt64): Int64 { Int64(x) }
public func narrow(x: Int64): UInt8 { UInt8(x) }
public func narrowS(x: UInt32): Int16 { Int16(x) }
public func roundTrip(x: Int64): Int32 { Int32(Int8(x)) }
public func less(x: Int32, y: Int32): Bool { x < y }
public func lessU(x: UInt32, y: UInt32): Bool { x < y }
public func above(x: Int8, y: Int8): Bool { x > y }
public func atLeast(x: UInt64, y: UInt64): Bool { x >= y }
public func atMost(x: Int64, y: Int64): Bool { x <= y }
public func equalU(x: UInt16, y: UInt16): Bool { x == y }
public func different(x: Int32, y: Int32): Bool { x != y }
public func addByte(x: Int8, y: Int8): Int8 { x + y }
public func subWord(x: UInt16, y: UInt16): UInt16 { x - y }
public func product(x: Int64, y: Int64): Int64 { x * y }
public func affine(x: UInt32, y: UInt32): UInt32 { x * 17 + y - 5 }
public func quotient(x: Int32, y: Int32): Int32 { x / y }
public func quotientU(x: UInt64, y: UInt64): UInt64 { x / y }
public func combo(x: Int32, y: Int32): Int32 { (x & y) ^ (x | y) }
public func right(x: Int32, y: Int8): Int32 { x >> y }
public func rightU(x: UInt16, y: Int64): UInt16 { x >> y }
public func left(x: Int64, y: Int64): Int64 { x << y }
public func leftU(x: UInt32, y: UInt8): UInt32 { x << y }
public func choose(x: Int32, y: Int32): Int32 { if (x < y) { x + y } else { x - y } }
public func clamp(x: Int16): Int16 {
    if (x < -5) { -5 } else if (x > 12) { 12 } else { x }
}
public func pick(x: UInt64, y: UInt64, z: UInt64): UInt64 {
    if (x >= y) { if (x >= z) { x } else { z } } else { if (y > z) { y } else { z } }
}
public func many(x: Int64): Int32 {
    match (x) { case 0 => 90; case 1 => 87; case 2 => 13; case _ => 42 }
}
public func sparse(x: Int32): Int32 {
    match (x) { case -3 => x+1; case 5 => x-1; case 9 => x*2; case 11 => x*3; case 19 => x+4; case _ => x }
}
public func color(x: Color): Int32 {
    match (x) { case Red => 12; case Green => 13; case Blue => 14; case Gray => 11 }
}
public func token(x: Token): Int64 {
    match(x) { case Empty => 99; case Number(n) => n; case Small(s) => Int64(s) }
}
public func tokenKind(x: Token): Int32 {
    match(x) { case Empty => 9; case Number(_) => 8; case Small(_) => 7 }
}
public func first(x: Leaf): Int8 { x.a }
public func field(x: Leaf): Int64 { x.b }
public func last(x: Leaf): Int16 { x.c }
public func deep(x: Tree): Int16 { x.leaf.c }
public func deeper(x: Tree): Int64 { x.leaf.b }
public func tag(x: Tree): Int32 { x.tag }
public func tup(x: (Int8, Int64, Int32)): Int32 { x[2] }
public func nested(x: (Int8, (Int16, Int32), Int64)): Int32 { x[1][1] }
public func pair(x: (Int64, Int64)): Int64 { x[0] - x[1] }
public func optInt(x: Option<Int64>): Int64 {
    match (x) { case Some(v) => v; case None => -7 }
}
public func optWord(x: Option<Int32>): Int32 {
    match (x) { case Some(v) => v + 1; case None => 0 }
}
public func optRef(x: Option<Object>): Int32 {
    match (x) { case Some(_) => 33; case None => -7 }
}
public func noneFirst(x: Option<Object>): Bool {
    match (x) { case None => true; case Some(_) => false }
}
