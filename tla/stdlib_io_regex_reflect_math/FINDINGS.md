# Wave 24 Formal Suite 6 — Findings & Verification Report

- **Suite directory**: `/tmp/wave24_codex_formal/stdlib_io_regex_reflect_math/`
- **Target tree**: `/root/cj_build/wt_010_stdlib/stdlib/libs/std/` (read-only audit; zero modifications)
- **Anchor repo**: `cangjie-runtime`
- **Verification engine**: Z3 5.5.0 SMT (BV8/BV32/BV64 + LIA) + executable state-machine / property checks
- **Anchored coverage**: **99 `.cj` files** (**50 brand-new** relative to existing `cjcj-formal/tla/*/anchors.json`), **813 verified symbols**, **287 verified source patterns**
- **Verification results**: **29/29 proofs passed**, **12/12 real-bug formal witnesses confirmed**, **10/10 negative-control mutants caught**, exit code `0` (~2.0s)

---

## 1. Domain Coverage & Formal Proof Summary

| Domain | Packages & Anchored Files | Key Proofs Verified in `run.py` |
|---|---|---|
| **Domain 1: Streams & Console I/O** | `std.io` (11), `std.console` (3) | `Z3-IO-1a/1b` (`BufferedInputStream` buffer bounds, fast-hit/refill/bypass, `seek(Current)` & `remainLength`), `Z3-IO-2` (`BufferedOutputStream` byte conservation), `Z3-IO-3a/3b` (`ByteBuffer.checkGrowSize` BV64 overflow & seek-past-EOF negative `_length` invariants), `SM-IO-4` (`ChainedInputStream` & `StringReader.readln` CRLF boundary splits), `Z3-IO-5` (`StringWriter.write(Int64)` `0u64 - UInt64(v)` exact magnitude incl. `Int64.Min`) |
| **Domain 2: Regular Expressions** | `std.regex` (6) | `Z3-REGEX-1` (`FindIterator`/`CJ_REGEX_MatchBatch`/`nextMatchOffset` ranking-function termination on empty & UTF-8 matches), `Z3-REGEX-2` (`MatchData` capture-group span & slice-safety), `Z3-REGEX-3` (`wordByte` BV8 wrapping bit-hack exactness over all 256 bytes), `PROP-REGEX-4` (`BytePattern` scanner vs reference regex engine) |
| **Domain 3: Reflection** | `std.reflect` (17) | `Z3-REFLECT-1a` (`InstanceFunctionInfo.apply` arity, abstract-entry, generic-arity, & argument subtype safety), `Z3-REFLECT-1b` (`ModifierInfo` BV32 bitmask bijectivity & `isMutable`/`isPublic`/`isAbstract`), `SM-REFLECT-2` (`TypeInfo.getOrCreate` UUID-keyed `HOT`/`PTR_MEMO`/`CACHE` invalidation on reload & `UUID == 0` exclusion) |
| **Domain 4: Unicode, Sort, Math, ArgOpt, Convert, SQL, Overflow, Core** | `std.unicode` (1), `std.sort` (5), `std.math` (12), `std.argopt` (1), `std.convert` (4), `std.database.sql` (19), `std.overflow` (6), `std.core` (14) | `Z3-UNICODE-1` (RFC 3629 1–4 byte UTF-8/Rune round-trip & lead/continuation/surrogate invariants), `Z3-SORT-1` (universal Z3 validity of `sort3Asc`, `sort4Asc`, `sort5Asc`, `sort8Asc` sorting networks), `Z3/PROP-SORT-2` (TimSort Fibonacci run-stack upper bound up to $2^{62}$ & Float NaN stable partitioning), `Z3-CONVERT-1a` (`decodeDigit` BV8 exactness), `Z3-CONVERT-1b(i)/(ii)` (`eightDigits` SWAR BV64 validator over all $2^{64}$ words & exact decimal value over all $10^8$ digit octets), `Z3-CONVERT-1c` (`fastParseSignedCore` `Int64.Min` & overflow exactness), `Z3-CONVERT-1d` (`Float64` NaN/`-0.0`/±Inf sign-bit classification), `Z3-MATH/OVERFLOW-1` (`leadingZeros` + `CarryingOp`/`CheckedOp` signed-add overflow equivalence), `Z3-SQL-1` (`ResourcePool.acquire` bounded-concurrency `entryCount <= maxSize`), `SM-ARGOPT-1` (`ArgParser` DFA termination & `--` barrier) |

---

## 2. Negative-Control Mutants (10/10 Caught)

| ID | Domain | Injected Defect | Catching Check & Counterexample |
|---|---|---|---|
| `MUT-01` | `std.io` | `BufferedInputStream.seek(Current(offset))` omits `- unreadLength()` | `Z3-IO-1a` SAT: `cap=1, curPos=0, availLen=1, physPos=1, offset=1` |
| `MUT-02` | `std.io` | `ByteBuffer.checkGrowSize` drops `oldSize > Int64.Max - additional` guard | `Z3-IO-3a` SAT: `oldSize=8939668716375522814, additional=4895391537929896512` (wraps negative) |
| `MUT-03` | `std.regex` | `nextMatchOffset` omits `+ 1` advance on empty match (`start == end`) | `Z3-REGEX-1` SAT: `length=0, offset=0, m_start=0, m_end=0` (zero progress) |
| `MUT-04` | `std.regex` | `wordByte` changes `b - b'0' <= 9` to `< 9` (drops `'9'`) | `Z3-REGEX-3` SAT: `b = 57` (`'9'`) |
| `MUT-05` | `std.reflect` | `InstanceFunctionInfo.apply` skips parameter count check | `Z3-REFLECT-1a` SAT: `param_cnt=1, arg_cnt=2` |
| `MUT-06` | `std.reflect` | `TypeInfo.getOrCreate` `HOT` hit skips `memo.uuid == uuid` check | `SM-REFLECT-2`: stale wrapper `(wid=1, uuid=101)` returned after reload `(uuid=202)` |
| `MUT-07` | `std.unicode` | 3-byte UTF-8 decoder omits surrogate range `0xD800..0xDFFF` exclusion | `Z3-UNICODE-1` SAT: `[0xED, 0xA0, 0x80]` (`U+D800`) |
| `MUT-08` | `std.sort` | `sort5Asc` drops final `(1, 2)` compare-exchange | `Z3-SORT-1` SAT: `[0, 2, 1, -2, -1]` produces unsorted output |
| `MUT-09` | `std.convert` | `fastParseSignedCore` uses `maxPos` (`2^63-1`) as limit for negative inputs | `Z3-CONVERT-1c` SAT: `is_neg=True, acc=9223372036854775808` (`Int64.Min` rejected) |
| `MUT-10` | `std.database.sql` | `ResourcePool.acquire` drops `entryCount < options.maxSize` guard | `Z3-SQL-1` SAT: `maxSize=1, entryCount=1, idleSize=0` (exceeds `maxSize`) |

---

## 3. Real Stdlib Bugs Found (12 Concrete Findings)

### BUG-01 — `std.io`: `readString` / `readStringUnchecked` ignore `InputStream.read()` short-read count and silently return NUL-padded strings
- **Location**: `stdlib/libs/std/io/io_utils.cj:27-42`
- **Root cause**:
  ```cj
  public func readString<T>(from: T): String where T <: InputStream & Seekable {
      var data = Array<Byte>(from.remainLength, repeat: 0)
      return try {
          from.read(data)
          String.fromUtf8(data)
      } catch (e: IllegalArgumentException) {
          throw ContentFormatException(e.message)
      }
  }
  ```
  `readString` (and `readStringUnchecked` on lines 37–41) calls `from.read(data)` once and discards its return value, even though `InputStream.read` (`stream.cj:29-31`) explicitly permits returning fewer than `data.size` bytes. In contrast, `readToEndWithSize` in the same file (`io_utils.cj:75-81`) loops until EOF.
- **Counterexample**: A `Seekable & InputStream` with `remainLength == 2` whose first `read(data)` writes 1 byte (`b'A'`) and returns `1` causes `readString` to return `"A\0"` instead of reading the second byte (Z3 witness: `remainLen=2, actualRead=1`). Additionally, if `from` was seeked past EOF (`remainLength < 0`, valid on `ByteBuffer`), `Array<Byte>(from.remainLength, repeat: 0)` throws `NegativeArraySizeException`; if `remainLength == 0` on a stream that checks `buffer.size == 0` before EOF, `readString` catches `IllegalArgumentException` and misreports it as `ContentFormatException`.
- **Fix**: Loop reading into `data[readSize..]` until `readSize == data.size` or `read` returns `0`, guard `remainLength <= 0`, and decode `data[..readSize]`.

---

### BUG-02 — `std.io`: `BufferedOutputStream.write` / `writeByte` ignore underlying stream closure
- **Location**: `stdlib/libs/std/io/buffered_output_stream.cj:66-103, 164-166`
- **Root cause**: `BufferedOutputStream.isClosed()` returns `_closed || outputStream.isClosed()` (line 165), but `write()` (line 67) and `writeByte()` (line 97) only check `if (_closed)`.
- **Counterexample**: Given `bos = BufferedOutputStream(file)` where `file.close()` is called directly (`_closed == false`, `outputStream.isClosed() == true`), `bos.isClosed()` returns `true`, yet `bos.write([1u8, 2u8])` succeeds without throwing `IOException` and silently buffers data until a later `flush()` (Z3 witness: `bos_closed=False, underlying_closed=True`).
- **Fix**: Check closure consistently when `T <: Resource` (or document and unify `_closed` vs `isClosed()`).

---

### BUG-03 — `std.regex`: Optional trailing named capture groups throw `IndexOutOfBoundsException`, and `groupCount()` under-reports capture count
- **Location**: `stdlib/libs/std/regex/match_data.cj:97-103, 117-119` & `stdlib/libs/std/regex/regex.cj:418-420`
- **Root cause**: PCRE2's `rc` equals one plus the highest capture group index that actually matched, NOT the pattern's total capture group count. When `Regex("a(?<opt>b)?").find("a", group: true)` matches, PCRE2 returns `rc = 1`, so `regex.cj:418-420` constructs `MatchData(..., rc: 1, positions: None)`. Subsequently `MatchData.matchPosition("opt")` (`match_data.cj:101`) resolves `index = 1` and throws `IndexOutOfBoundsException("Unmatched group index: 1.")` (or indexes `groups[2]` out of bounds when `rc = 2` on `Regex("a(?<g1>b)?(?<g2>c)?")` matched against `"ab"`). By contrast, a non-trailing unmatched optional group in `Regex("a(?<opt>b)?(c)")` on `"ac"` returns `Position(-1, -1)` and `matchString("opt") == ""` without throwing. Furthermore, `MatchData.groupCount()` returns `rc - 1` (`0` instead of `1`).
- **Counterexample**: `Regex("a(?<opt>b)?").find("a", group: true).getOrThrow().matchString("opt")` throws `IndexOutOfBoundsException` instead of returning `""` (Z3 witness: `total_groups=1, rc=1, named_idx=1`).
- **Fix**: Size `positions` to `CJ_REGEX_GetCaptureCount(re) + 1`, fill slots `[rc .. total]` with `Position(-1, -1)`, and return `Position(-1, -1)` for unmatched trailing groups in `matchPosition(group: String)`.

---

### BUG-04 — `std.regex`: `Matcher.setRegion` fails to reset `replaceOffset` / `replacedOption`, causing corrupted slices or `IndexOutOfBoundsException`
- **Location**: `stdlib/libs/std/regex/matcher.cj:164-191, 267-286` (compare `resetRegion()` at lines 302–313)
- **Root cause**: `Matcher.setRegion(beginIndex, endIndex)` updates `begin`, `end`, `replacedAtEnd`, and `iteratorOffset`, but leaves `replaceOffset` and `replacedOption` stale from earlier `replace(replacement)` calls. On the next `replace(replacement)` call (line 178), `replaced[..position.start + replaceOffset]` slices with an out-of-sync offset.
- **Counterexample**:
  1. `let m = Regex("aaaa").matcher("aaaa")`
  2. `m.replace("X")` sets `replacedOption = Some("X")`, `replaceOffset = -3`, `begin = 4`.
  3. `m.setRegion(0, 4)` sets `begin = 0, end = 4`, keeping `replaceOffset = -3`.
  4. `m.replace("Y")` finds match at `Position(0, 4)` and evaluates `replaced[..0 + (-3)]` (`replaced[..-3]`) -> **`IndexOutOfBoundsException`** (Z3 witness: `orig_len=4, m1_len=4, repl1_len=1, m2_start=0` -> `slice_idx=-3`). With a growing replacement (`Regex("a").matcher("aa")`, `replace("XXX")`, `setRegion(0, 2)`, `replace("Y")`), it silently produces `"XXYa"` instead of `"Ya"`.
- **Fix**: Reset `replaceOffset = 0` and `replacedOption = None` inside `setRegion` (matching `resetRegion`), or recompute replacement state per region.

---

### BUG-05 — `std.regex`: `Regex.replace(input, replacement)` throws `IndexOutOfBoundsException` on empty input `""`
- **Location**: `stdlib/libs/std/regex/regex.cj:505-527`
- **Root cause**: `replace(input, replacement)` delegates to `replace(input, replacement, 0)`, whose bounds check is `if (index < 0 || index >= input.size)` (line 522). For `input == ""`, `index == 0 >= 0` throws `IndexOutOfBoundsException`, even though `Regex("").find("")` and `Regex("").replaceAll("", "X")` both allow matching at offset `0` on an empty string.
- **Counterexample**: `Regex("").replace("", "X")` throws `IndexOutOfBoundsException("Index out of bounds: index is 0, but size is 0.")` while `Regex("").replaceAll("", "X")` returns `"X"` (Z3 witness: `input_size=0, index=0`).
- **Fix**: Allow `index == 0` when `input.isEmpty()` (or `index > input.size` for `replace(input, replacement)`).

---

### BUG-06 — `std.reflect`: `checkMethodDeclaringClassType` / `InstanceVariableInfo.checkDeclaringClassType` reject subtype receivers; `checkStaticDeclaringType` swaps expected/got
- **Location**: `stdlib/libs/std/reflect/function_info_cjnative.cj:979-986, 122-127`, `variable_info_cjnative.cj:159-166`, `class_type_info_cjnative.cj:144`
- **Root cause**: Both `checkMethodDeclaringClassType` (`function_info_cjnative.cj:982`) and `InstanceVariableInfo.checkDeclaringClassType` (`variable_info_cjnative.cj:162`) test `if (declaringClassTypeInfo != instanceTypeInfo)` (exact `qualifiedName` equality) instead of `!instanceTypeInfo.isSubtypeOf(declaringClassTypeInfo)`. Likewise `ClassTypeInfo.construct(args)` (`class_type_info_cjnative.cj:144`) resolves constructors via exact `matchesParameters` equality rather than subtype matching. Additionally, `checkStaticDeclaringType` (`function_info_cjnative.cj:125`) prints `"expected '${thisType.qualifiedName}', got '${name}'"` with expected and actual reversed.
- **Counterexample**: Given `open class Base { public var x = 1; public func f() { x } }` and `class Derived <: Base {}`, invoking `ClassTypeInfo.of<Base>().getInstanceFunction("f", []).apply(Derived(), [])` or `getInstanceVariable("x").getValue(Derived())` throws `IllegalTypeException("Invalid instance type: expected 'Base', got 'Derived'.")` (Z3 witness: `decl_ty=1 (Base), recv_ty=2 (Derived)`).
- **Fix**: Replace `declaringClassTypeInfo != instanceTypeInfo` with `!instanceTypeInfo.isSubtypeOf(declaringClassTypeInfo)` and swap the error message arguments in `checkStaticDeclaringType`.

---

### BUG-07 — `std.reflect`: `findLastTopLevelDot` ignores `<...>` brackets and `TypeInfo.parseGeneric` corrupts `->` function arrows
- **Location**: `stdlib/libs/std/reflect/enum_type_info_cjnative.cj:543-560` & `stdlib/libs/std/reflect/type_info_cjnative.cj:363-402`
- **Root cause**:
  1. In `findLastTopLevelDot`, the depth counter is literally named `angle`, yet the `match` only tracks `(` and `)` and omits `<` and `>`.
  2. In `TypeInfo.parseGeneric` (`type_info_cjnative.cj:378`), `case '>' =>` does not skip `->` arrows (unlike `hasTrailingGenericInput` on line 308 and `TypeTemplateParser.parseGenericString` on line 101, which both check `bytes[idx - 1] != b'-'`).
- **Counterexample**:
  1. `EnumConstructorInfo.get("default.E.M1<std.io.ByteBuffer>")` splits at index 19 (`std.io` `.` `ByteBuffer>`), producing `enumQualifiedName = "default.E.M1<std.io"` and `signature = "ByteBuffer>"` -> `IllegalTypeException`.
  2. `TypeInfo.get("Box<(Int64)->String>")` passes `hasTrailingGenericInput`, then `parseGeneric` treats `>` in `->` as a generic closer and rewrites the string into `"std.core.Box<std.core.(Int64)->std.core.String>"`.
- **Fix**: Track both `()` and `<>` (skipping `->`) in `findLastTopLevelDot`, and guard `qualifiedName[idx - 1] != b'-'` in `TypeInfo.parseGeneric`.

---

### BUG-08 — `std.database.sql`: `PooledDatasource` initializes `maxIdleSize = 0`, causing every health-check tick to evict all idle connections; `keepaliveTime` setter does not restart timer
- **Location**: `stdlib/libs/std/database/sql/pooled_datasource.cj:23, 43-51, 85-92`, `pool_option.cj:27`, `resource_pool.cj:67-79, 365-370`
- **Root cause**: `PooledDatasource` passes `DEFAULT_MAX_IDLE_CONNS = 0i32` directly to `Options(...)`, expecting `<= 0` to mean `Int32.Max` (as documented on `PooledDatasource.maxIdleSize` line 111). However, `Options.init` stores `0` verbatim without normalizing `<= 0` to `Int32.Max` (that normalization only lives in the `maxIdleSize` setter at `resource_pool.cj:72-78`, which is also unsynchronized). In `appendLegalIdleEntry` (`resource_pool.cj:365-370`), `maxIdleLimit = min(0, 10) = 0`, so `Int32(list.size) >= maxIdleLimit` (`0 >= 0`) is always `true` and every idle connection is discarded every 60 seconds. Additionally, setting `PooledDatasource.keepaliveTime` mutates `pool.options.keepaliveTime` without calling `pool.backgroundCheckIdleLife()`, so the repeating timer never updates.
- **Counterexample**: Construct `let ds = PooledDatasource(driverDs)` without setting `ds.maxIdleSize`; `checkIdleTimeout()` evaluates `list.size (0) >= maxIdleLimit (0)` -> discards all idle connections (Z3 witness: `maxIdleSize=0, maxSize=10, listSize=0`).
- **Fix**: Normalize `maxIdleSize <= 0 -> Int32.Max` (and `maxSize <= 0 -> Int32.Max`) inside `Options.init` / `ResourcePool.init`, synchronize `maxIdleSize` access under `mux`, and call `pool.backgroundCheckIdleLife()` from `keepaliveTime` setter.

---

### BUG-09 — `std.database.sql`: `ResourcePool.getIdleEntry` leaks `entryCount` on invalid idle entries; `ProxyConnection.state` / `getMetaData` bypass `isClosed()`
- **Location**: `stdlib/libs/std/database/sql/resource_pool.cj:151-180` & `stdlib/libs/std/database/sql/proxy_conn.cj:24-35`
- **Root cause**:
  1. In `ResourcePool.getIdleEntry`, if an entry popped from `idleEntry` has `!isclosed` and `(!v.isValid || v.discarded)` with `!v.discarded` (i.e. marked invalid but not yet discarded), the function neither calls `this.discard(v)` nor decrements `entryCount` / removes `v` from `liveEntries`. It falls through to check `entryCount >= options.maxSize`, permanently leaking the pool slot and underlying resource (Z3 witness: `maxSize=1, entryCount=1, closed=False, isValid=False, discarded=False`).
  2. `ProxyConnection.prepareStatement` and `createTransaction` check `if (isClosed()) { throw SqlException("Connection closed") }`, but `state` (`proxy_conn.cj:24-28`) and `getMetaData()` (`proxy_conn.cj:30-32`) directly dereference `delegate` without checking `isClosed()`, even after `close()` returned `delegate` to the pool for reuse by another thread.
  3. Furthermore, `PooledDatasource.close()` (`pooled_datasource.cj:187-196`) documents *"Blocks until all connections are returned to pool and closed"*, but `ResourcePool.close()` only discards currently idle entries and returns immediately while checked-out connections remain active against a closed `datasource`.
- **Fix**: Call `this.discard(v)` when `!valid` in `getIdleEntry` before creating a replacement; enforce `isClosed()` checks in `ProxyConnection.state` and `getMetaData()`.

---

### BUG-10 — `std.math.numeric`: `BigInt(IntNative.Min)` produces wrong magnitude on 32-bit platforms (`!UInt64(UIntNative.Max >> 1)`)
- **Location**: `stdlib/libs/std/math/numeric/big_int.cj:322-333` (and inverted error text at line 167)
- **Root cause**:
  ```cj
  if (n == IntNative.Min) {
      (!UInt64(UIntNative.Max >> 1), true)
  }
  ```
  On 32-bit targets (`arm`, `wasm32`), `UIntNative.Max >> 1` is `0x7FFF_FFFF` (32-bit). Zero-extending to `UInt64` yields `0x0000_0000_7FFF_FFFFu64`, and bitwise-inverting all 64 bits yields `0xFFFF_FFFF_8000_0000u64` instead of `0x0000_0000_8000_0000u64` ($2^{31}$). Also, `BigInt.init(sign: Bool, magnitude: Array<Byte>)` at line 167 throws `"value cannot be zero when sign is true"` in the `else` branch where `sign` is actually `false`.
- **Counterexample**: On 32-bit targets, `BigInt(IntNative.Min)` constructs `-18446744071562067968` (`-0xFFFFFFFF80000000`) instead of `-2147483648` (`-0x80000000`) (Z3 BV64 witness confirmed).
- **Fix**: Compute `UInt64(UIntNative.Max >> 1) + 1u64` (works identically on 32-bit and 64-bit targets without sign-extension inversion).

---

### BUG-11 — `std.core`: `Range<Rune>` crashes with `IllegalArgumentException` on empty `r'\0'..r'\0'` and valid closed ranges ending at `r'\u{D7FF}'` or `r'\u{10FFFF}'`
- **Location**: `stdlib/libs/std/core/range.cj:38-40, 78-83, 104-111` & `stdlib/libs/std/core/countable.cj:148-157`
- **Root cause**:
  1. `Range<T>.iterator()` (`range.cj:39`) eagerly evaluates `last()` even when `isEmpty()` is `true`. For the empty range `r'\0'..r'\0'` (`isClosed = false, step = 1`), `last()` calls `r'\0'.next(-1)` (`countable.cj:155`), computing `Rune(0xFFFF_FFFFu32)` -> throws `IllegalArgumentException`.
  2. `RangeIterator<T>.next()` (`range.cj:104-111`) sets `hasNext = (res != _last)` and then **unconditionally** executes `cur = cur.next(_step)` even when `hasNext` just became `false`. For `r'\u{D7FF}'..=r'\u{D7FF}'` (or any closed range ending at `U+D7FF`), the final element triggers `Rune(0xD800u32)` (UTF-16 surrogate -> throws `IllegalArgumentException`). For `r'\u{10FFFF}'..=r'\u{10FFFF}'`, it triggers `Rune(0x110000u32)` -> throws `IllegalArgumentException` (Z3 BV32 witness: `end_cp = 55295 = 0xD7FF`).
- **Fix**: In `Range.iterator()`, skip calling `last()` when `isEmpty()` is `true`; in `RangeIterator.next()`, only advance `cur = cur.next(_step)` inside `if (hasNext)`.

---

### BUG-12 — `std.argopt` & `std.convert`: `parseArguments` rejects bare `"-"` as empty option; `Rune.parse` accepts unescaped `"'''"` and `"'\\'"`
- **Location**: `stdlib/libs/std/argopt/arg_opt.cj:714-725` & `stdlib/libs/std/convert/base.cj:155-183`
- **Root cause**:
  1. In `ArgParser.parse` (`arg_opt.cj:715-720`), `cur == "--"` enters `ParseState.End`, but `cur == "-"` satisfies `cur[0] == b'-'`, transitions to `ParseState.Option`, slices `cur[1..]` to `""`, and throws `ArgumentParseException("Option name cannot be empty.")` — breaking the standard CLI `"-"` stdin positional convention (which deprecated `ArgOpt` explicitly preserved at line 284: `arg != "-" && arg != "--"`).
  2. In `std.convert/base.cj:174-177`, `strToChar` returns `Some(data[1])` for any 3-rune input `'X'` without rejecting unescaped `'` or `\`, so `Rune.parse("'''")` returns `r'\''` and `Rune.parse("'\\'")` returns `r'\\'`.
- **Counterexample**: `parseArguments(["-"], [])` throws `ArgumentParseException` instead of placing `"-"` in `nonOptions`; `Rune.tryParse("'''")` returns `Some(r'\'')` instead of `None`.
- **Fix**: Treat `cur == "-"` as `ParseState.NonOption` in `ArgParser.parse`; reject `data[1] == r'\'' || data[1] == r'\\'` in `strToChar`'s `data.size == 3` branch.
