# Bounded Audit of `stdx.fuzz`, `stdx.dynamicLoader`, `stdx.contract`, `stdx.net.http` & `stdx.encoding.url.Form`

Source revision `6fdc0db8bfeedc1b2132bd5f17722f527ab3874f` in `/tmp/wt_stdx_enc_log` (`cangjie-stdx`). Citations are relative to `src/stdx/`. These are pure finite-state and logic models with zero native library dependencies; `anchors.json` verifies symbol/pattern alignment against production sources.

| Check | Observed result |
| --- | --- |
| TLC (`FuzzDataProviderState.tla` / `.cfg`) | Passed all 8 invariants (`TypeOK`, `Conservation`, `Monotonicity`, `RejectionAtomic`, `ArraySpan`, `IntegerRange`, `AsciiBound`, `UtfBound`): 3,319 distinct states, 0 errors |
| Python BFS (`bfs_stdx_fuzz_contract_loader.py`) | Exit 0; all 6 sub-models passed and all 19 negative controls detected |
| Source anchors (`anchors.json`) | All symbol and pattern checks passed across 8 source files |

## Non-Blocking Findings (`[FIND]`)

These three witnesses execute directly in `bfs_stdx_fuzz_contract_loader.py` without mutating the model and capture observable edge behaviors in the production logic:

1. **`[FIND] consumeString(1) returns 'abc' on ASCII or stalls on a four-byte unit`** (`fuzz/data_provider.cj:399-418`, `fuzz/native/utf8_fix.c`):
   `consumeString(maxLength)` sizes its UTF-8 peek window to `min(3 * maxLength, remaining)` bytes and passes that slice to `CJ_fix_to_utf8`. On pure ASCII input `b"abc"`, `consumeString(1)` consumes and returns all 3 characters (`"abc"`) instead of capping at 1 character; conversely, on a leading 4-byte sequence such as `b"\xf0\x80\x80\x80"`, a 3-byte window cannot fit one complete unit, so `CJ_fix_to_utf8` returns `0` and the cursor stalls at `offset = 0`.
2. **`[FIND] unavailable ELF AUTO backend skips the default-scope probe`** (`dynamicLoader/opensslSymbols.c:440-462,653-683`):
   When `SelectBackendOnce()` falls into the `unavailable` backend on ELF (neither configured paths nor `dlopen` candidates succeeded), `FindFunction()` short-circuits before probing `RTLD_DEFAULT`, even if the host binary already exports OpenSSL symbols in the default scope.
3. **`[FIND] a later semicolon segment alone can select the POST body`** (`net/http/http_request.cj:576-580`):
   `HttpRequest.form` checks `hv.splitAnyMatch(SEMICOLON, "application/x-www-form-urlencoded")` across all semicolon-delimited segments of `Content-Type`, so a header like `text/plain; application/x-www-form-urlencoded` (where the media type appears in a parameter segment rather than the primary media type) still routes `POST`/`PUT`/`PATCH` to `readFormBody()`.

## Verified Properties and Coverage

- **`FuzzDataProvider` + `utf8_fix.c` (`FuzzDataProviderState.tla` + `provider()`)**:
  TLC exhaustively verifies cursor bounds, conservation (`offset + remaining = Len(data)`), monotonicity, atomic rejection on negative counts or exhaustion, exact array spans, 8/16-bit signed/unsigned little-endian decoding, ASCII masking, and maximal valid UTF-8 prefix consumption across 3,319 distinct states. Python BFS extends this across 794 tapes (3,815 states, 255,605 edges), all 8/16-bit integers, and 65,792 UTF-8 repair probes, with 8 negative controls.
- **`dynamicLoader/opensslSymbols.c` (`loader()`)**:
  Exhaustive BFS (125 states, 5,856 edges, 33 concurrent publication edges) verifies configuration freeze (`CJ_OpenSSL_SetPath`), once-only backend selection (`main` / `dl` / `unavailable`), handle ownership and alias-free `dlclose`, symbol probe order (`RTLD_DEFAULT` vs preferred/fallback handles), and first-nonzero-wins atomic cache publication, with 4 negative controls.
- **`contract/macros/generate/constructor.cj` (`contracts()`)**:
  Exhaustive 128-case verification of constructor contract gates (`enabled`), precondition blocking, `$pre` snapshot ordering before body execution, exception dispatch bypassing `ensures`, and normal-exit `throws`/`ensures` ordering, with 2 negative controls.
- **`net/http` fields/cookies/request & `encoding/url/form.cj` (`cookies()`, `forms()`, `requests()`)**:
  Exhaustive validation of HTTP token/header/cookie/path byte grammars (2,866 byte strings) and cookie domain label rules (3,912 domains), `Form` edit/encode/parse round-trip & 4,096-item cap BFS (129 states, 1,548 edges, plus 4096/4097 boundaries), and `HttpRequest.form` method/content-type routing and caching (42 combinations), with 5 negative controls.

## Reproduction

```bash
python3 scripts/check_source_anchors.py --stdx /tmp/wt_stdx_enc_log --no-siblings
python3 tla/stdx_fuzz_contract_loader/bfs_stdx_fuzz_contract_loader.py
```
