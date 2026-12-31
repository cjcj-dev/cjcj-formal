# Findings for cangjie-runtime stdlib

**No production defect was confirmed by the checked conditions.** There is no original-source SAT witness or corresponding fix to report. The SAT results in the replay are negative controls. Most conditions check consistency with a frozen source baseline, so a pre-existing error can pass those checks. Unselected paths and externally implemented operations remain outside the result.

## Results by package

The inventory contains 49 package names. Three have no symbols in the engine's production scan. The counts below give distinct concrete symbols with evidence in this suite alone.

| Package | Bodies | L2 | Confirmed defects |
| --- | ---: | ---: | --- |
| `std` | 3 | 1 | None confirmed |
| `std.argopt` | 44 | 43 | None confirmed |
| `std.ast` | 1458 | 1199 | None confirmed |
| `std.binary` | 58 | 58 | None confirmed |
| `std.collection` | 805 | 692 | None confirmed |
| `std.collection.concurrent` | 177 | 170 | None confirmed |
| `std.concurrent` | 11 | 9 | None confirmed |
| `std.console` | 65 | 60 | None confirmed |
| `std.convert` | 169 | 164 | None confirmed |
| `std.core` | 1558 | 1455 | None confirmed |
| `std.crypto` | 0 | 0 | No bodies |
| `std.crypto.cipher` | 2 | 2 | None confirmed |
| `std.crypto.digest` | 4 | 4 | None confirmed |
| `std.database` | 0 | 0 | No bodies |
| `std.database.sql` | 184 | 181 | None confirmed |
| `std.deriving` | 25 | 17 | None confirmed |
| `std.deriving.api` | 130 | 96 | None confirmed |
| `std.deriving.builtins` | 67 | 43 | None confirmed |
| `std.deriving.impl` | 97 | 63 | None confirmed |
| `std.deriving.resolve` | 98 | 84 | None confirmed |
| `std.env` | 128 | 120 | None confirmed |
| `std.fs` | 390 | 363 | None confirmed |
| `std.interop` | 8 | 8 | None confirmed |
| `std.interop.arkts` | 0 | 0 | No bodies |
| `std.io` | 155 | 139 | None confirmed |
| `std.math` | 260 | 260 | None confirmed |
| `std.math.numeric` | 323 | 316 | None confirmed |
| `std.net` | 1038 | 916 | None confirmed |
| `std.objectpool` | 11 | 11 | None confirmed |
| `std.overflow` | 534 | 532 | None confirmed |
| `std.posix` | 104 | 82 | None confirmed |
| `std.process` | 324 | 284 | None confirmed |
| `std.random` | 39 | 38 | None confirmed |
| `std.ref` | 9 | 9 | None confirmed |
| `std.reflect` | 422 | 348 | None confirmed |
| `std.regex` | 127 | 106 | None confirmed |
| `std.runtime` | 61 | 60 | None confirmed |
| `std.sort` | 179 | 176 | None confirmed |
| `std.sync` | 352 | 333 | None confirmed |
| `std.time` | 261 | 250 | None confirmed |
| `std.unicode` | 60 | 57 | None confirmed |
| `std.unittest` | 1597 | 1174 | None confirmed |
| `std.unittest.common` | 270 | 256 | None confirmed |
| `std.unittest.diff` | 74 | 63 | None confirmed |
| `std.unittest.mock` | 347 | 246 | None confirmed |
| `std.unittest.mock.internal` | 30 | 21 | None confirmed |
| `std.unittest.mock.mockmacro` | 37 | 26 | None confirmed |
| `std.unittest.prop_test` | 348 | 278 | None confirmed |
| `std.unittest.testmacro` | 402 | 248 | None confirmed |

## What the controls show

At `stdlib/libs/std/core/array.cj:339`, `Array.slice` rejects a range extending beyond the array. For model `std063_0025`, Z3 checked the inputs `this.len = 0`, `start = 0`, `len = 1`. The original decision agrees with its contract (UNSAT for disagreement). Replacing the outermost `||` with `&&` lets that input pass (SAT for disagreement). This is an injected mutation. The independent slice check also uses a widened 65-bit endpoint to avoid overflow in the specification.

Other checked properties include the continuation-byte interval at both ends of a normalized string slice, a TreeMap binary-search midpoint that stays within a nonempty interval, aligned SwissTable word pairs under the capacity invariant, and native wrapping shifts on 32-bit and 64-bit words.
