# stdx HTTP/2, HPACK, WebSocket and parser verification

Run the complete suite with Python 3, z3-solver 4.13.3 or later, Git and the JRE and TLC jar under `/tmp/npt_tlc_dl`.

```sh
python3 run_spec_stdx_http2_hpack_ws.py
python3 run_spec_stdx_http2_hpack_ws.py --stdx /root/cj_build/wt_010_stdx --revision WORKTREE
STDX_ROOT=/root/cj_build/wt_010_stdx python3 check_spec_stdx_http2_ws_smt.py
python3 bfs_tlc.py
```

The default root is `/root/cj_build/wt_010_stdx`. The runner reads `e03488a9c40d547486c34996e0e6691405432d7d` from Git at that root, since the available checkout has HEAD `0e83bcf0`. Of the 21 anchored files, only `str.cj` and `utils.cj` differ. The CLI takes precedence over STDX_ROOT. Other roots default to their working files. Use `--revision COMMIT` to select a Git revision explicitly. No checkout, build, or network access is required during verification. The TLC subprocess runs in a temporary directory inside this suite.

## Reading the result

A zero exit means TLC, graph comparison, SMT obligations, negative controls and source bindings passed. Verification errors, solver unknowns, timeouts, missing symbols and unrecognized binding changes fail the run. Source deviations are reported separately with line numbers computed from the selected files. **FIND-UNSOUND** indicates a wrong result or an extra acceptance. **FIND-FP** indicates a missed or rejected valid case.

The proofs compare hand-written operational relations against declarative protocol conditions. They apply to the modeled inputs and outputs. Cangjie has not been compiled or mechanically translated. The source layer checks selected guards and updates, extracts constants, codewords and character sets, and replays focused examples. A passing suite cannot establish equivalence of entire Cangjie functions or exclude other defects.

## Checks and bounds

The TLA+ model uses nine independent projections. Missing edges represent rejection. For each reachable decision state, Soundness requires every operational edge to belong to the reference relation. Completeness requires every reference edge to be available. Intermediate states retain the event label, including on self-loops. The Python BFS independently generates initial states and successors and compares the complete labeled graph to TLC's DOT export. There are 1,244 states and 2,610 edges including intermediate states. TLC controls admit an orphan continuation or remove a legal END_STREAM transition. Python checks that adding and removing graph edges are both detected.

Each of 24 Z3 checks has a 15,000 ms timeout per query. It requires a common witness, UNSAT for each directional difference and SAT for a deliberately altered relation. Operational models with known source deviations express the intended behavior. The findings remain visible outside those proofs.

| Area | TLC and BFS | Additional SMT coverage |
|---|---|---|
| [HTTP/2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | Seven phases for one stream, local and remote actions, field block ownership on IDs 1 and 3, two credits capped at 3 and signed SETTINGS deltas | Frame shapes for types 0–9, 31-bit identifiers, 24-bit lengths, block ordering, signed flow, joint DATA and padding debit, queued and pending receive credit |
| [HPACK](https://www.rfc-editor.org/rfc/rfc7541.html) | FIFO sizes 33, 34, 103 and seven capacities up to 102, 5-bit prefix with two sampled extension digits, symbol offsets and padding | Up to four prior entries, 32-bit cap, three pending updates, prefix widths 1–8, all nonnegative Int64 canonical encodings and checked decode steps. All 257 source codes are compared to canonical intervals rebuilt from Appendix B lengths. EOS is excluded from data |
| [WebSocket](https://www.rfc-editor.org/rfc/rfc6455.html#section-5) | Ready, text, binary and received Close, continuation, interleaved control and representative length and status classes | All opcodes, masks, RSV, minimal lengths, FIN, 16-bit status codes, close reason validity as a Boolean. Extension-free profile including codes 1012–1014 |
| [Cookie](https://www.rfc-editor.org/rfc/rfc6265.html#section-4.1.1) | Trimmed name/value DFA including quoted values and embedded equals | All byte classes and pairs up to eight bytes after trimming and removing attributes |
| [Multipart](https://www.rfc-editor.org/rfc/rfc2046.html#section-5.1.1) | Decoded boundary length 1–70 and final space rule | Full byte alphabet, lengths 0–71, ordinary and closing delimiter suffixes up to seven bytes including transport padding |

The projections omit scheduling, races, global stream allocation, late-frame exceptions, header semantics, actual UTF-8 decoding, ring memory layout, cookie storage and multipart file I/O. The HPACK wire proof is for canonical encoder output. The checked decode step also considers redundant groups within the implementation's nine-octet extension budget.

## Observed deviations at e03488a9

The runner prints 18 observations across three files. Several arise from a shared rule or statement.

* `frame.cj:45,63` maps PRIORITY_UPDATE to decimal 10 on write and read. [RFC 9218 §7.1](https://www.rfc-editor.org/rfc/rfc9218.html#section-7.1) assigns decimal 16.
* `frame.cj:102,359,462,625,673,726,831` selects ProtocolError for frame size violations covered by [RFC 9113 §4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.2).
* `frame.cj:361,627` uses incorrect byte ranges for padded [HEADERS](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) and [PUSH_PROMISE](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6). The former truncates the dependency field. With PADDED set and zero padding, the latter decodes promised stream 2 as 0.
* `http_handler.cj:297–298` uses a case-sensitive prefix and splits at equals without parsing the parameter name or quoting. The four witnesses exercise mixed case, a quoted boundary, an unrelated parameter and a different subtype. See [RFC 9110 §8.3.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.3.1) and [RFC 7578 §4.1](https://www.rfc-editor.org/rfc/rfc7578.html#section-4.1).
* `utils.cj:305` rejects interior spaces. `http_handler.cj:589,563` rejects preambles or transport padding on delimiter lines. See [RFC 2046 §5.1.1](https://www.rfc-editor.org/rfc/rfc2046.html#section-5.1.1).
