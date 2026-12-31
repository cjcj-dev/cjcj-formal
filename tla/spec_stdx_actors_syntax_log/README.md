# stdx actors, syntax, logging and utility contracts

Run from this directory with Python 3 and `z3-solver` 4.13.3 or newer.

```sh
python3 run_spec_stdx_actors_syntax_log.py
python3 run_spec_stdx_actors_syntax_log.py --stdx /root/cj_build/wt_010_stdx
STDX_ROOT=/root/cj_build/wt_010_stdx python3 check_spec_stdx_actors_syntax_log_smt.py
```

Both scripts accept a checkout root or its `src/stdx` directory. The option takes precedence over the environment variable. The default is `/root/cj_build/wt_010_stdx`. The runner uses the JRE and `tla2tools.jar` under `/tmp/npt_tlc_dl`, with temporary working directories here. No network or Cangjie build is needed.

The supplied checkout was at `0e83bcf0`. All 44 anchored files matched the bytes of `e03488a9c40d547486c34996e0e6691405432d7d` during review, including the two JSON stream dependencies. The runner checks 195 symbol occurrences and an aggregate digest of those files. A drift warning means that the review may need updating. Missing bindings, unexpected solver results, an inconsistent graph or a surviving mutant fail the run. Source findings are non-blocking.

## What is proved

Soundness excludes an observation allowed by the implementation model and forbidden by the reference contract. Completeness excludes a permitted observation missing from that model. TLC tests both inclusions at each reachable state. Each SMT pair asks Z3 for one counterexample in each direction. Both queries must be UNSAT, and the two corresponding faulty variants must be SAT. Each solver has a 15,000 ms timeout. An unknown answer fails.

| Area | Scope |
| --- | --- |
| Actor | TLC explores three admission tickets, FIFO capacity two, one worker, and each combination of success, exception and error. A result vector is compared with completion history. Polling reads without changing state. Worker cancellation closes admissions in the model, drains and then stops. Under weak fairness and returning closures, draining terminates. Priority is a separate stable two-job check and a symbolic ten-queue scan. SMT checks the actual default capacity of 1000. |
| Syntax | Half-open positions use one-based lines and rune columns after CRLF normalization. The token check compares adjacent spans within contiguous file runs given the lexical end. Binary precedence and associativity cover additive, multiplicative and exponentiation expressions. Python's AST is an independent parser for the shared arithmetic subset. |
| Logging | The message overload uses inclusive level filtering. A closed sink suppresses writes. Inherited attributes precede local ones. The models cover field delimiters, byte-level escape choices, and JSON escape buffer boundaries. Quoted key and value samples are decoded with Python JSON. |
| Effect | Two nested immediate frames with three cases each, last matching case first, fallback to default, parent visibility, restoration and finalizer order for values, exceptions and errors. |
| Base64 and hex | Symbolic quartet acceptance including padding position and unused bits, triplet bit packing, length, nibble packing, fast path and whitespace completion. Empty hex input is valid. Nonempty whitespace-only input is rejected as tested upstream. The source checks extract all byte classifications and evaluate Cangjie bit expressions with a limited grammar. |
| Intern | Positive first configuration, size guards, competing misses with a locked recheck, promotion and overflow eviction for a one-entry spool chunk. Identity is conditional on residency. |

The Python BFS uses per-ticket states and projects them onto TLC's queue and history. It compares every vertex and edge of the DOT dump. There are 190 actor states and 1,287 independent data inputs with self-loops. TLC evaluates the data contracts. The BFS enumerates their inputs, while the source checks and Z3 separately exercise their semantics. The complete graph has 1,477 states and 1,606 edges.

TLC mutants 1 through 5 offer the second queued ticket, omit cancellation, lose publication, accept bad padding and suppress equal-level messages. BFS separately tests overlap, reordering, a dropped drain and a missing cancellation. Z3 checks 31 relation pairs and 62 faulty directions.

## Reading the findings

The positive obligations apply to the abstractions above. Source checks compare selected operations against stronger end-to-end expectations and print file and line evidence. These are static source witnesses and small executable transcriptions. The suite does not compile stdx or invoke the native parser. It assumes ordinary queue, mutex, atomic, and raw string view semantics. Arithmetic on positions and allocation sizes assumes representable results. Scheduling inside library primitives, nonreturning closures, garbage collection timing and general Cangjie grammar are outside the model.

- **Source positions and printing.** In `-x`, the translator snapshots the operand offset before advancing over the operator. Identifier accessors use UTF-8 byte sizes where the offset path counts runes. The runner groups affected sites by file. It also checks keyword references, triple-quote metadata, lost grouping in unary and postfix constructors, and overlap at the public token position guard. Later native parsing can still reject a token stream that passes this guard.
- **Formatting and ownership.** Nested text object keys can consume delimiters and produce identical text for distinct maps. Before configuration the byte-array overload of interning returns a raw view that can change after the call. This uses the semantics of `String.withRawData`, which retains the array storage. The configured miss path calls `clone()`.
- **Conditional findings.** A self-post to a full bounded mailbox blocks the only consumer. This is a progress hazard outside the fair drain assumptions. Preserving nonzero file IDs across token conversion and requiring one physical line per SimpleLogger message are explicit round-trip and framing expectations. The zero-timeout finding is a documentation conflict. The actors API guide promises an unlimited wait, while `tests/backports/wave18b_actors_internal_test.cj` requires polling.
- **Intentional behavior.** `ActorFuture` has no per-future cancellation API. Only the dispatcher thread is cancelled. The direct `log(record)` entry point bypasses the convenience filter by design, as exercised by `tests/backports/encoding_logger_test.cj`.

`[FIND-UNSOUND]` denotes an unexpected result, unsafe acceptance or violated invariant. `[FIND-FP]` is reserved for a valid input rejected by the implementation. No independent false rejection was confirmed on the reviewed files.
