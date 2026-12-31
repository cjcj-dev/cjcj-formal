# Findings: deep_stdlib_stdx_safety

`python3 findings.py` reproduces all five. For each one, Z3 finds a counterexample in the current body (SAT) and none once the fix below is applied (UNSAT). For F1 and F2 the solved fix is a stand-in: it sets a non-zero `size` where the real fix would report an error. They come from solving and reading the source; no compiled library was run. All five are in cangjie-stdx.

| ID | Location | Symbol | Impact |
|---|---|---|---|
| F5 | `src/stdx/net/http/message_utils.cj:207` (used at 222-228) | `hasNoLeadingZeros`, `checkCl` | Request smuggling risk: `Content-Length: 1_0` is read as 10 |
| F2 | `src/stdx/crypto/x509/native/der_cert.c:502` | `DYN_CJGetX509ExtKeyUsage` | A malformed or repeated extended key usage (EKU) extension is reported as "no restriction" |
| F1 | `src/stdx/crypto/x509/native/der_cert.c:467,475` | `StoreExtKeyUsageResult` | The same wrong result when `malloc` fails |
| F3 | `src/stdx/crypto/x509/der_parser.cj:75` | `DerParser.parseDerType` | Non-DER tag encodings are accepted |
| F4 | `src/stdx/crypto/x509/der_parser.cj:103` | `DerParser.parseDerIntU64` | Padded base-128 numbers are accepted |

## F5: Content-Length accepts `_` between digits
RFC 9110 8.6 defines `Content-Length = 1*DIGIT`. `checkCl` only checks the first octet, then calls `Int64.tryParse`. That function accepts Cangjie literal separators (`stdlib/libs/std/convert/parsable.cj:174`, `tryParseCompInt`).

- **Witness:** `n=4, bytes 57 48 95 48`, which is `Content-Length: 90_0`, accepted as 900. `1_0` is accepted as 10.
- **Model check:** `findings.py` also runs eight known inputs through the model (`123`, `1_0`, `9`, `1__0`, `12x`, `012`, `:`, `1_`), and all give the expected result. The witness search covers values of 1 to 4 octets.
- **Read, not modelled:** `getTryDataAndFlagCore` (`parsable.cj:1296`), which sits between the two parser stages. For input that starts with a digit it returns offset 0 and no sign.
- **Impact:** a proxy that rejects, ignores or reads this value differently disagrees with stdx about where the body ends. HTTP/1.1 reaches this through `checkClAndTe` (`utils.cj:645`), and HTTP/2 through `stream_server2_0.cj:952`.
- **Also, from reading only:** `-0` is accepted as 0, because a leading `-` passes `hasNoLeadingZeros` and the `cl < 0` test does not catch it.
- **Fix:** at the top of `hasNoLeadingZeros`, return false if any octet is outside `0`-`9`, and drop the `s[0] == b'-'` case.

## F2: an undecodable EKU looks the same as no EKU
`X509_get_ext_d2i` is called with `crit = NULL`. OpenSSL returns NULL both when the extension is absent (`crit == -1`) and when it is repeated (`-2`) or cannot be decoded (`0` or `1`). Every case leaves `size = 0`, which the comment at line 465 defines as "unrestricted". A failed `d2i_X509` at line 498 also returns an empty list.

- **Witness:** `cert != NULL, ext = NULL, crit = 0`, returns with `size = 0`.
- **Impact:** code that reads `X509Certificate.extKeyUsage` to decide what a certificate may be used for sees no restriction. This suite does not claim that chain verification is bypassed.
- **Fix:** pass `&crit`, and report an error to the Cangjie caller when the result is NULL and `crit != -1`.

## F1: an allocation failure looks the same as no EKU
Both `malloc` failure branches return with `size = 0`, and the Cangjie side turns that into an empty array without an error.

- **Witness:** `extusage != NULL, sk_num = 1`, `malloc` returns NULL, returns with `size = 0`.
- **Impact:** same as F2, but only when memory runs out.
- **Fix:** return a status and throw `X509Exception` in `getX509ExtKeyUsage`.

## F3: high-tag form accepted for tag numbers below 31
X.690 8.1.2.2 requires the single-octet form for tag numbers 0 to 30.

- **Witness:** `size=2, bytes 0x5F 0x05`, accepted as application tag 5, which must be encoded as `0x45`.
- **Impact:** two encodings give the same `DerType`. `formDerType` (`der.cj:98`) builds the tag again from the parsed value, so re-encoded bytes can differ from the signed bytes.
- **Fix:** after the identifier is read, throw when `typeIdentifierBits == 0x1f && typeIdentifier < 31`.

## F4: leading 0x80 octet accepted in base-128 numbers
X.690 8.1.2.4.2 (tags) and 8.19.2 (object identifiers) forbid a leading `0x80`.

- **Witness:** `size=2, bytes 0x80 0x00`, accepted as 0.
- **Impact:** several encodings decode to the same number.
- **Fix:** throw when `iterations == 0 && next == 0x80u8`.

## Packages with no confirmed defect
None confirmed in std.core, std.collection, std.sync, std.fs, std.net, stdx encoding/json, or stdx net/tls. That covers only the properties and limits in `README.md`; it does not show these packages are free of defects.

Two suspects were checked and dropped:
- `File.setLength` returns early without freeing its result. That result is a static object (`file_system.h:118`), so nothing leaks.
- `parseIPv6Scope` finds an index in `origin` and slices `src`. Both callers pass the same string.

`unproven.json` lists every body and property that could not be proved. Most depend on what the caller guarantees, or hand ownership to someone else. They were not reviewed one by one and are not claimed as defects.
