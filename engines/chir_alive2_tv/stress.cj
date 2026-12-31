package tv

public func incMax(x: Int64): Int64 { x + 1 }
public func decMin(x: Int32): Int32 { x - 1 }
public func negMin(x: Int8): Int8 { -x }
public func absMin(x: Int16): Int16 { if (x < 0) { -x } else { x } }
public func mulEdge(x: Int16, y: Int16): Int16 { x * y }
public func sumGuard(x: Int8): Int8 { if (x < 127) { x + 1 } else { 127 } }
public func subEdge(x: UInt8): UInt8 { x - 1 }
public func unsignedMax(x: UInt64): UInt64 { if (x == 18446744073709551615) { 0 } else { x + 1 } }
public func signedMin(x: Int64): Int64 { if (x == -9223372036854775808) { 0 } else { -x } }
public func addCancel(x: Int32): Int32 { (x + 17) - 17 }
@OverflowWrapping
public func roll(x: UInt8): UInt8 { x + 1 }
@OverflowWrapping
public func wrapMul(x: Int32): Int32 { x * 31 + 1 }
@OverflowWrapping
public func wrapSub(x: UInt16, y: UInt16): UInt16 { (x - y) + y }
@OverflowWrapping
public func wrapDiv(x: Int8, y: Int8): Int8 { x / y }
public func quotient(x: Int32, y: Int32): Int32 { x / y }
public func rest(x: Int16, y: Int16): Int16 { x % y }
public func divNeg(x: Int64): Int64 { x / -1 }
public func remNeg(x: Int64): Int64 { x % -1 }
public func safeDiv(x: Int16, y: Int16): Int16 { if (y == 0) { 0 } else { x / y } }
public func unsignedDiv(x: UInt32, y: UInt32): UInt32 { x / y }
public func unsignedMod(x: UInt32, y: UInt32): UInt32 { x % y }
public func shortAnd(x: Int32, y: Int32): Bool { y != 0 && x / y > 1 }
public func shortOr(x: UInt16, y: UInt16): Bool { y == 0 || x % y == 0 }
public func lazyBool(b: Bool, x: Int8): Bool { !b || (x > 0 && x + 1 > 0) }
public func shiftSigned(x: Int32, n: Int64): Int32 { x >> n }
public func shiftUnsigned(x: UInt32, n: UInt32): UInt32 { x >> n }
public func shiftLeft(x: Int8, n: Int8): Int8 { x << n }
public func guardedShift(x: UInt64, n: Int64): UInt64 { if (n >= 0 && n < 64) { x << n } else { x } }
public func maskShift(x: UInt32, n: UInt64): UInt32 { x >> (n & 31) }
public func rotate(x: UInt32): UInt32 { (x << 7) | (x >> 25) }
public func signBit(x: Int32): Int32 { x >> 31 }
public func bitMix(x: UInt16, y: UInt16): UInt16 { (x & y) | ((x ^ y) & 255) }
public func xorTwice(x: Int64, y: Int64): Int64 { (x ^ y) ^ y }
public func powerTwo(x: UInt64): Bool { x != 0 && (x & (x - 1)) == 0 }
public func order(x: Int32, y: Int32): Int32 { if (x < y) { x } else { y } }
public func uorder(x: UInt64, y: UInt64): UInt64 { if (x > y) { x } else { y } }
public func clamp(x: Int64): Int64 { if (x < -5) { -5 } else if (x > 19) { 19 } else { x } }
public func nested(x: Int32, y: Int32): Int32 { if (x < y) { if (y < 0) { x } else { y } } else { x - y } }
public func diff(x: Int64, y: Int64): Int64 { if (x >= 0 && y >= x) { y - x } else { -1 } }
public func transitive(x: Int32, y: Int32, z: Int32): Bool { if (x < y && y < z) { x < z } else { false } }
public func redundant(x: Int16): Int16 { if (x > 10) { if (x > 3) { 4 } else { 5 } } else { 6 } }
public func constFold(x: Int64): Int64 { let a = 3 + 4; if (a > 0) { x * a } else { 1 } }
public func deadArm(x: Int64, y: Int64): Int64 { if (2 * 3 == 7) { x / y } else { x } }
public func deadCalc(x: Int16): Int16 { let unused = x ^ 127; x }
public func liveTrap(x: Int8): Int8 { let unused = x + 1; x }
public func plusTwo(x: Int32): Int32 { x + 2 }
public func inlineCall(x: Int32): Int32 { if (x < 20) { plusTwo(x) } else { x } }

public func rawRead(a: Array<Int64>, i: Int64): Int64 { a[i] }
public func sizeOnly(a: Array<Int64>): Int64 { a.size }
public func guardedRead(a: Array<Int64>, i: Int64): Int64 { if (i >= 0 && i < a.size) { a[i] } else { -1 } }
public func upperOnly(a: Array<Int64>, i: Int64): Int64 { if (i < a.size) { a[i] } else { -1 } }
public func lastItem(a: Array<Int64>): Int64 { if (a.size > 0) { a[a.size - 1] } else { 0 } }
public func adjacent(a: Array<Int64>, i: Int64): Int64 { if (i >= 0 && i < a.size - 1) { a[i + 1] ^ a[i] } else { 0 } }
public func loopBce(a: Array<Int64>): Int64 { var s = 0; var i = 0; while (i < 4 && i < a.size) { s += a[i]; i++ }; s }
public func loopTrap(a: Array<Int64>): Int64 { var s = 0; var i = 0; while (i < 3) { s = s ^ a[i]; i++ }; s }
public func reverseBce(a: Array<Int64>): Int64 { var i = 3; var s = 0; if (a.size >= i) { while (i > 0) { i--; s = s | a[i] } }; s }
public func choose(x: Option<Int64>): Int64 { match (x) { case Some(v) => v; case None => 0 } }
public func fallback(x: Option<Int64>, y: Int64): Int64 { match (x) { case None => y; case Some(v) => v + 1 } }
public enum Color { Red | Green | Blue }
public func colorId(c: Color): Int64 { match (c) { case Red => -1; case Green => 0; case Blue => 1 } }
