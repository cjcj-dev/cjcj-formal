package corpus
import std.collection.*

public func byteLength(s: String): Int64 { s.size }
public func sameBytes(a: String, b: String): Bool { a == b }
public func hashWord(x: Int64): Int64 { x.hashCode() }
public func defaultWord(x: Int64): Int64 {
    var h = DefaultHasher()
    h.write(x)
    h.finish()
}
public func containsKey(m: HashMap<Int64, Int32>, k: Int64): Bool { m.contains(k) }
public func lookupKey(m: HashMap<Int64, Int32>, k: Int64): Int32 { m.get(k) ?? -1 }
public func capture(x: Int32, y: Int32): Int32 {
    let add = { a: Int32 => a + x }
    add(y)
}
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

// Word-size dependent fields and pointer-bearing records.
public struct Ticket <: Hashable {
    public let lane: UIntNative
    public let number: UInt64
    public let flags: UInt16
    public init(a: UIntNative, b: UInt64, c: UInt16) { lane = a; number = b; flags = c }
    public func hashCode(): Int64 { Int64(number ^ (UInt64(lane) << 32) ^ UInt64(flags)) }
}
public func ticketHash(t: Ticket): Int64 { t.hashCode() }
public func ticketId(t: Ticket): UIntNative { t.lane }
public func ticketFlags(t: Ticket): UInt16 { t.flags }
public func sameLane(a: Ticket, b: Ticket): Bool { a.lane == b.lane }
public struct Label {
    public let prefix: UInt8
    public let text: String
    public let code: Int32
    public init(p: UInt8, s: String, c: Int32) { prefix = p; text = s; code = c }
}
public func labelCode(x: Label): Int32 { x.code }
public func labelWidth(x: Label): Int64 { x.text.size + Int64(x.prefix) }
public func nativeHigh(x: IntNative): Int64 { Int64(x) }
public func nativeUnsigned(x: UIntNative): UInt64 { UInt64(x) }
public func wordLow(x: UInt64): UIntNative { UIntNative(x) }
public func wordSum(x: UIntNative, y: UIntNative): UIntNative { x + y }
public func wordIndex(x: IntNative, n: Int32): IntNative { x >> n }
public func sameSize(a: String, b: String): Bool { a.size == b.size }
public func lookupNext(m: HashMap<Int64, Int32>, k: Int64, d: Int32): Int32 {
    match (m.get(k + 1)) { case Some(v) => v ^ d; case None => d }
}
public func hashPair(x: Int64, y: Int64): Int64 {
    var h = DefaultHasher()
    h.write(x)
    h.write(y)
    h.finish()
}

// Capturing lambdas, including two captured variables and repeated calls.
public func maskClosure(x: UInt64, m: UInt64, b: UInt64): UInt64 {
    let mix = { v: UInt64 => (v & m) ^ b }
    mix(x)
}
public func twice(x: Int64, d: Int64): Int64 {
    let bump = { v: Int64 => v * 3 + d }
    bump(bump(x))
}

public func signedHigh(x: Int64, n: Int32): Int64 { x >> n }
public func unsignedHigh(x: UInt64, n: UInt64): UInt64 { x >> n }
public func upperHalf(x: UInt64): UInt32 { UInt32(x >> 32) }
public func joinHalves(a: UInt32, b: UInt32): UInt64 { (UInt64(a) << 32) | UInt64(b) }
public func leftWide(x: Int64, n: Int64): Int64 { x << n }
public func toggleWide(x: UInt64, n: UInt8): UInt64 { x ^ (1u64 << n) }
public func blendWide(x: UInt64, y: UInt64, m: UInt64): UInt64 { (x & m) | (y & (!m)) }
public func splitSign(x: Int64): Int64 { x ^ (x >> 63) }
public func topBits(x: Int64, y: Int64): Bool { (x & y) < 0 }
public func nextWord(x: UInt32): UInt64 { UInt64(x) + 1 }

public func strideMix(x: Int32): Int32 {
    var i: Int32 = 1; var a = x
    while (i <= 9) { a = (a << 1) ^ i; i += 2 }
    a
}
public func coupled(x: Int64, y: Int64): Int64 {
    var a = x; var b = y; var i = 0
    while (i < 5) { let t = a; a = b; b = t + b; i++ }
    a ^ b
}
public func byteFold(x: UInt32): UInt32 {
    var n = 0; var s: UInt32 = 0
    while (n < 32) { s += (x >> n) & 255; n += 8 }
    s
}
public func stopBit(x: Int64): Int64 {
    var i = 0
    while (i < 6 && (x & (1 << i)) == 0) { i++ }
    i
}
public func unsignedSteps(x: UInt8, n: UInt8): UInt8 {
    var a = x; var i: UInt8 = 0
    while (i < 4 && i < n) { a = (a ^ i) + 1; i++ }
    a
}
public enum Phase { Cold | Warm | Hot | Done }
public func phaseScore(x: Phase): Int32 { match(x) { case Cold => 0; case Warm => 2; case Hot => 7; case Done => -1 } }
public func phaseMask(x: Phase, v: Int32): Int32 { match(x) { case Hot => v & 15; case Cold => v >> 1; case Done => -v; case Warm => v } }
public func sigOk(x: Signal): Bool { match(x) { case Pending(n) => n >= 0; case Failure(_) => false; case Ready => true } }
public func optMask(x: Option<UInt32>, y: UInt32): UInt32 { match(x) { case None => y; case Some(v) => (v ^ y) & 255 } }
public func optPositive(x: Option<Int64>): Bool { match(x) { case None => false; case Some(v) => v > 0 } }
public func nicheFlip(x: Option<Object>, b: Bool): Bool { match(x) { case None => b; case Some(_) => !b } }
public func tryLeft(x: Int32, n: Int64): Int32 {
    var a = x
    try { a = x << n } catch (_: ArithmeticException) { a = -8 } finally { a -= 2 }
    a
}
public func tryMod(x: Int16, d: Int16): Int16 {
    var a = x
    try { a = x % d } catch (_: ArithmeticException) { a = -3 } finally { a = a ^ 31 }
    a
}
public func tryUnsigned(x: UInt32, d: UInt32): UInt32 {
    var a = x
    try { a = x / d } catch (_: ArithmeticException) { a = 0 } finally { a += x }
    a
}
public func tryTwice(x: Int8, d: Int8, e: Int8): Int8 {
    var a = x
    try { a = x / d; a = a / e } catch (_: ArithmeticException) { a += 1 } finally { a += 3 }
    a
}
public func rightMask(x: UInt64, n: Int16): UInt64 { (x >> n) & 65535 }
@OverflowThrowing
public func checkedQuot(x: Int16, y: Int16): Int16 { x / y }
@OverflowThrowing
public func checkedDelta(x: Int8, y: Int8): Int8 { (x + y) - y }
public func tupleDeep(x: ((Int8, Int64), (Int16, Int32))): Int64 { x[0][1] + Int64(x[1][0]) }
