package cjcj::chir.opt

import cjcj::chir.*
import cjcj::basic.DiagnosticEngine
import cjcj::option.{GlobalOptions, SanitizerCoverageType}
import std.unittest.*
import std.unittest.testmacro.*

@Test
class RangeContract {
    @TestCase
    func formalSignedByteIndices(): Unit {
        let n = ArenaNumber(1)
        for (x in -128..128) {
            let rank = UInt64(x + 128)
            let expectedBits = if (x < 0) { UInt64.Max - UInt64(-1 - x) } else { UInt64(x) }
            @Assert(n.Bits(rank), expectedBits)
            for (size in [0, 1, 7, 127, 128]) {
                let actual = n.IndexTarget(ArenaInterval(rank, rank), UInt64(size))
                let expected = if (x >= 0 && x < size) { 0u32 } else { 1u32 }
                @Assert(actual, expected)
            }
        }
        @Expect(ArenaNumber(15).IndexTarget(ArenaInterval(0, 0), 1), ARENA_INVALID_ID)
    }

    @TestCase
    func formalWideningAndJoin(): Unit {
        let n = ArenaNumber(6)
        for (a in 0u64..4u64) {
            for (b in a..5u64) {
                for (c in 0u64..5u64) {
                    for (w in [false, true]) {
                        let (j, _) = ArenaJoinFact(n, ArenaInterval(a, b), ArenaInterval(c, c), false, w)
                        @Assert(j.lo, if (w && c < a) { 0u64 } else { min(a, c) })
                        @Assert(j.hi, if (w && c > b) { 255u64 } else { max(b, c) })
                    }
                }
            }
        }
    }

    @TestCase
    func formalSanitizerOptions(): Unit {
        for (pc in [false, true]) {
            for (level in [SanitizerCoverageType.SCK_NONE, SanitizerCoverageType.SCK_FUNCTION]) {
                let o = GlobalOptions()
                o.sancovOption.pcTable = pc
                o.sancovOption.coverageType = level
                let actual = ArenaSanitizerCoverage(o).RunOnPackage(ChirArenaPackage(ChirTypeArena()), DiagnosticEngine())
                @Expect(actual, !pc && level == SanitizerCoverageType.SCK_NONE)
            }
        }
    }
}
