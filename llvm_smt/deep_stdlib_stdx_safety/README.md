# deep_stdlib_stdx_safety

`run.py` parses the real function bodies at run time and executes them symbolically. Each model checks the current body (UNSAT) and a mutated copy (SAT). Roots come from `STDLIB_ROOT` and `STDX_ROOT`.

- `mem_*` (332 models): one of these per function: leaks, double free, use before a null check, writes past an allocation (C); lock balance, release of pinned arrays and native memory, index range, division by zero, shift width (Cangjie). The property is general, applied to the real body.
- `dom_*` (51 models): hand-written rules from X.690, RFC 9112/9113/7541/8259, Unicode and hash table invariants, in `specs.py`.

383 models cover 306 distinct symbols, because some symbols have more than one.

## Limits
- `mem_*` models were chosen by `build.py` because they prove and have a mutant that fails. `unproven.json` lists the rest.
- Loops are either abstracted or unrolled to a fixed bound. Examples: `findPrevSlash` paths up to 8 octets, `processDotDot` up to 10, chunk size exactly 16 digits.
- Exceptions thrown inside called functions are not modelled, so release on those paths is not proved.
- About 940 of 7,381 function bodies are outside the parser or model, mostly property getters.
- No dedicated rule for: OpenSSL error queue, AEAD nonce and tag, HMAC/PBKDF2/HKDF output bounds, the full `canonicalPath` result, CRLF injection in header fields (only the multipart boundary is covered), Flat Tape nesting in `json_tape.c`, symlink and permission checks. JSON nesting is covered for the writer and the stream reader stack.

- Two IPv4 proofs take up to about 4 s per pair on a loaded machine. `run.py` retries a `dom_*` check once if it returns `unknown`; a second `unknown` fails the run.

## Commands
- `python3 run.py`: all proofs
- `python3 findings.py`: defects in `FINDINGS.md`
- `python3 scripts/check_source_anchors.py`: anchor check, from the repository root
- `python3 build.py && python3 anchors.py`: regenerate models and anchors
