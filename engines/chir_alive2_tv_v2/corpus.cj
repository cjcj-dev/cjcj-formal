package corpus

public struct Duo<T> {
    public let a: T
    public let b: T
    public init(a: T, b: T) { this.a = a; this.b = b }
    public func pick(b: Bool): T { if (b) { this.a } else { this.b } }
    public func get(): T { a }
}
public class Cell<T> {
    public let value: T
    public init(v: T) { value = v }
    public func read(): T { value }
    public func choose(b: Bool, other: T): T { if (b) { value } else { other } }
}
public enum Signal { Ready | Pending(Int32) | Failure(Int16) }
public struct Record {
    public let a: Int8
    public let b: Int64
    public let c: Int16
    public init(a: Int8, b: Int64, c: Int16) { this.a = a; this.b = b; this.c = c }
}

public func steps(x: Int32, n: Int32): Int32 {
    var i: Int32 = 0
    var s = x
    while (i < n && i < 5) { s = s * 3 + i; i++ }
    s
}
public func duoPick(x: Duo<Int32>, b: Bool): Int32 { x.pick(b) + x.get() }
public func cellRead(x: Cell<Int64>): Int64 { x.read() + 2 }
public func cellSelect(x: Cell<Int32>, b: Bool, v: Int32): Int32 { x.choose(b, v) }
public func tryQuot(x: Int32, y: Int32): Int32 {
    var z: Int32 = 1
    try { z = x / y } catch (_: ArithmeticException) { z = 5 } finally { z += 7 }
    z
}
public func sigValue(x: Signal): Int32 { match(x) { case Ready => 9; case Pending(n) => n; case Failure(f) => Int32(f) } }
public func niche(x: Option<Object>, y: Int32): Int32 { match(x) { case Some(_) => y; case None => -1 } }
public func optTest(x: Option<Int16>): Int16 { match(x) { case Some(n) => n + 2; case None => -1 } }
public func recordAdd(x: Record): Int64 { x.b + Int64(x.c) }
public func tupleMix(x: (Int32, (Int16, Int32))): Int32 { x[0] ^ x[1][1] }
public func divTest(x: Int8, y: Int8): Int8 { x / y }

// Counted loops. The induction variable is bounded in the program itself.
public func reverseSum(x: Int64): Int64 {
    var i = 6; var a = x
    while (i > 0) { a = a + (x ^ i); i-- }
    a
}
public func strideMix(x: Int32): Int32 {
    var i: Int32 = 1; var a = x
    while (i <= 9) { a = (a << 1) ^ i; i += 2 }
    a
}
public func triangular(n: Int64): Int64 {
    var i = 1; var a = 0
    while (i <= 6 && i <= n) { a += i; i++ }
    a
}
public func downTo(n: Int64, seed: Int64): Int64 {
    var i = 4; var a = seed
    while (i > 0 && i > n) { a = a * i; i-- }
    a
}
public func byteFold(x: UInt32): UInt32 {
    var n = 0; var s: UInt32 = 0
    while (n < 32) { s += (x >> n) & 255; n += 8 }
    s
}
public func coupled(x: Int64, y: Int64): Int64 {
    var a = x; var b = y; var i = 0
    while (i < 5) { let t = a; a = b; b = t + b; i++ }
    a ^ b
}
public func stopBit(x: Int64): Int64 {
    var i = 0
    while (i < 6 && (x & (1 << i)) == 0) { i++ }
    i
}
public func innerCount(x: Int64): Int64 {
    var a = x; var i = 0
    while (i < 3) { var j = 0; while (j <= i) { a = (a ^ i) + j; j++ }; i++ }
    a
}
public func divLoop(x: Int16, y: Int16): Int16 {
    var a = x; var i: Int16 = 0
    while (i < 2) { a = a / y; i++ }
    a
}
public func unsignedSteps(x: UInt8, n: UInt8): UInt8 {
    var a = x; var i: UInt8 = 0
    while (i < 4 && i < n) { a = (a ^ i) + 1; i++ }
    a
}

// Cases, tag refinements, payloads and nullable references.
public enum Phase { Cold | Warm | Hot | Done }
public func phaseScore(x: Phase): Int32 { match(x) { case Cold => 0; case Warm => 2; case Hot => 7; case Done => -1 } }
public func phaseMask(x: Phase, v: Int32): Int32 { match(x) { case Hot => v & 15; case Cold => v >> 1; case Done => -v; case Warm => v } }
public func phaseIsOpen(x: Phase): Bool { match(x) { case Cold => false; case Done => false; case _ => true } }
public func sigScale(x: Signal, k: Int32): Int32 { match(x) { case Failure(e) => Int32(e) - k; case Ready => k; case Pending(n) => n * k } }
public func sigOk(x: Signal): Bool { match(x) { case Pending(n) => n >= 0; case Failure(_) => false; case Ready => true } }
public func optMask(x: Option<UInt32>, y: UInt32): UInt32 { match(x) { case None => y; case Some(v) => (v ^ y) & 255 } }
public func optDiv(x: Option<Int8>, y: Int8): Int8 { match(x) { case Some(d) => y / d; case None => y } }
public func optPositive(x: Option<Int64>): Bool { match(x) { case None => false; case Some(v) => v > 0 } }
public func optPair(x: Option<Int32>, y: Option<Int32>): Int32 {
    match(x) { case Some(a) => match(y) { case Some(b) => a - b; case None => a }; case None => -1 }
}
public func nicheFlip(x: Option<Object>, b: Bool): Bool { match(x) { case None => b; case Some(_) => !b } }
public func nicheTwo(x: Option<Object>, y: Option<Object>): Int32 {
    match(y) { case None => 0; case Some(_) => match(x) { case None => 1; case Some(_) => 2 } }
}
public func nicheGuard(x: Option<Object>, v: Int16, d: Int16): Int16 { match(x) { case None => v; case Some(_) => v / d } }

// Specialization and inlining of generic method bodies.
public func duoDelta(x: Duo<Int64>, b: Bool): Int64 { x.pick(b) - x.pick(!b) }
public func duoMask(x: Duo<UInt16>, b: Bool): UInt16 { x.pick(b) & 255 }
public func duoMin(x: Duo<Int32>): Int32 { x.pick(x.a < x.b) }
public func duoNarrow(x: Duo<Int64>): Int16 { Int16(x.get() >> 8) }
public func cellXor(x: Cell<UInt32>, m: UInt32): UInt32 { x.read() ^ m }
public func cellClamp(x: Cell<Int16>, m: Int16): Int16 { x.choose(x.read() < m, m) }
public func cellGuard(x: Cell<Int8>, d: Int8): Int8 { x.read() / d }
public func cellPair(x: Cell<Int64>, y: Cell<Int64>, b: Bool): Int64 { x.choose(b, y.read()) - y.read() }
public func duoCell(x: Duo<Int32>, y: Cell<Int32>, b: Bool): Int32 { y.choose(!b, x.pick(b)) + x.b }

// Exceptional successors and cleanup on the normal and caught paths.
public func tryMod(x: Int16, d: Int16): Int16 {
    var a = x
    try { a = x % d } catch (_: ArithmeticException) { a = -3 } finally { a = a ^ 31 }
    a
}
public func tryLeft(x: Int32, n: Int64): Int32 {
    var a = x
    try { a = x << n } catch (_: ArithmeticException) { a = -8 } finally { a -= 2 }
    a
}
public func tryRight(x: UInt16, n: Int8): UInt16 {
    var a = x
    try { a = x >> n } catch (_: ArithmeticException) { a = x + 1 } finally { a = a & 255 }
    a
}
public func tryUnsigned(x: UInt32, d: UInt32): UInt32 {
    var a = x
    try { a = x / d } catch (_: ArithmeticException) { a = 0 } finally { a += x }
    a
}
public func tryPath(x: Int8, d: Int8, b: Bool): Int8 {
    var a = x
    try { if (b) { a = x / d } } catch (_: ArithmeticException) { a = d } finally { a = a ^ 7 }
    a
}
public func tryTwice(x: Int8, d: Int8, e: Int8): Int8 {
    var a = x
    try { a = x / d; a = a / e } catch (_: ArithmeticException) { a += 1 } finally { a += 3 }
    a
}
public func tryEscape(x: Int16, d: Int16, n: Int16): Int16 {
    var a = x
    try { a = x / d } catch (_: ArithmeticException) { a = 1 } finally { a = a >> n }
    a
}
public func tryReturn(x: Int32, d: Int32): Int32 {
    var a = x
    try { return x / d } catch (_: ArithmeticException) { a = 2 } finally { a += 3 }
    a
}

// Arithmetic and bit operations.
public func divBias(x: Int16, y: Int16): Int16 { (x - 1) / y }
public func remBias(x: Int32, y: Int32): Int32 { (x + 3) % y }
public func divMask(x: UInt16, y: UInt16): UInt16 { (x / (y | 1)) & 63 }
public func remByte(x: UInt8, y: UInt8): UInt8 { x % y }
public func guardedQuot(x: Int8, y: Int8): Int8 { if (y == -1) { -x } else { x / y } }
public func floorBits(x: Int16, n: Int64): Int16 { (x >> n) ^ (x >> 15) }
public func leftMask(x: UInt8, n: UInt32): UInt8 { x << (n & 7) }
public func rightMask(x: UInt64, n: Int16): UInt64 { (x >> n) & 65535 }
public func crossShift(x: UInt32, y: UInt32, n: Int32): UInt32 { (x << n) | (y >> (32 - n)) }
public func blendBits(x: UInt32, y: UInt32, mask: UInt32): UInt32 { (x & mask) | (y & (!mask)) }
public func highByte(x: UInt32): UInt8 { UInt8((x >> 24) ^ x) }
public func lowBit(x: Int32): Int32 { x & (-x) }
public func clearBit(x: UInt64, n: Int64): UInt64 { x & (!(1u64 << n)) }
public func signExtend(x: UInt32): Int64 { Int64(Int8(x & 255)) }
@OverflowThrowing
public func checkedQuot(x: Int16, y: Int16): Int16 { x / y }
@OverflowThrowing
public func checkedDelta(x: Int8, y: Int8): Int8 { (x + y) - y }
@OverflowThrowing
public func checkedMix(x: Int8, y: Int8): Int8 { (x + 1) ^ y }

// Nested aggregate layout and field selection.
public struct Bundle {
    public let key: Int32
    public let data: Record
    public init(k: Int32, r: Record) { key = k; data = r }
}
public func recordSign(x: Record): Bool { x.a < 0 && x.c >= 0 }
public func recordPack(x: Record): Int32 { (Int32(x.a) << 16) | Int32(x.c) }
public func recordChoose(x: Record, b: Bool): Int64 { if (b) { x.b } else { Int64(x.a) } }
public func bundleSum(x: Bundle): Int64 { x.data.b + Int64(x.key) }
public func bundleTail(x: Bundle): Int32 { Int32(x.data.c) ^ x.key }
public func bundleTag(x: Bundle): Int8 { x.data.a }
public func tupleSwap(x: (Int64, Int64), b: Bool): Int64 { if (b) { x[1] - x[0] } else { x[0] - x[1] } }
public func tupleQuot(x: (Int8, Int8, Int8)): Int8 { x[2] / (x[0] + x[1]) }
public func tupleDeep(x: ((Int8, Int64), (Int16, Int32))): Int64 { x[0][1] + Int64(x[1][0]) }
public func tupleWide(x: (UInt8, UInt16, UInt32)): UInt64 { (UInt64(x[2]) << 32) | UInt64(x[0]) }
