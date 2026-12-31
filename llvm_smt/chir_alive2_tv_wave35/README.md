# Wave 35 compiler translation validation

Run the suite and its independent anchor checks from this directory.

```sh
TMPDIR=/root/cj_build/.tmp_work python3 llvm_smt/chir_alive2_tv_wave35/run.py
python3 scripts/check_source_anchors.py --cjcj "$CJCJ_ROOT"
z3 wave35.smt2
z3 findings.smt2
```

The runner uses Python 3, Z3Py and the local formal coverage engine. It defaults to `CJCJ_ROOT=/root/cj_build/wt_010_int_cjcj`. The compiler checkout is read only. No compiler build or execution is required.

## Evidence

| Primary anchor package | Proofs | Mutants |
|---|---:|---:|
| chir | 82 | 82 |
| codegen | 192 | 192 |
| wasmemit | 238 | 238 |
| lltext | 6 | 6 |
| Total | 518 | 518 |

Each model has one declaration anchor. The 518 distinct positive queries share 37 primary declarations. The extraction also reads helper bodies and records the 80 declaration spans and digests in `sources.json`. The runner rebuilds queries from source and rejects drift in the manifests or replay files. Use `run.py --emit` only to regenerate those files after reviewing a source or model change.

Each fixed query asks whether a source-derived outcome can disagree with its specification. Each negative control changes a guard, operand, opcode, width, branch or return. Some SAT searches use a concrete witness constraint to keep expensive multipliers out of the search. Positive queries never use those witness constraints. Each solver has a 5000 ms timeout. A timeout, unexpected verdict or duplicate positive script fails the run. The runner uses separate worker processes and preserves manifest order.

`wave35.smt2` contains the 518 paired queries with independent resets. `findings.smt2` contains 13 additional SAT reproductions with models. See [FINDINGS.md](FINDINGS.md) for their interpretation. The runner also checks these verdicts before reporting success.

The suite anchors are checked by the repository-wide `scripts/check_source_anchors.py` and resolved to declarations by `engines/symbol_coverage_engine/symbol_coverage.py`.

## Scope and assumptions

- The suite validates local lowering rules. It reads Cangjie function spans and specializes supported source patterns. LLVM primitives, IEEE operations and Wasm instructions have explicit Z3 semantics. These checks do not compile complete programs or invoke Alive2.
- The symbolic target selector uses 0 for x86_64, 1 for aarch64, 2 for wasm32-js and 3 for wasm32-wasi. The first pair has 64-bit native integers and pointers. The second pair shares the 32-bit target. Width-specific proofs are reused for aliases. Native width selection is checked against CHIR, codegen and Wasm. The additional ABI probes use masked counts and divisor two. Separate fixed-width proofs cover unconstrained counts and variable divisors.
- `native.py` checks LLVM arithmetic, CHIR overflow predicates, checked Option construction, guarded division and remainder, shifts and constant powers 0–8. The 32/64-bit product consumer lemmas quantify over any full product, with a separate low-word multiplication proof. Exact power overflow uses a polynomial proof over a real superset of integer inputs. Once a sticky overflow flag is set the wrapped intermediate is unobservable to the checked or saturated result.
- `wasm.py` specializes compiler-time branches and interprets selected stack instruction streams, including locals and structured conditionals. Inputs use canonical register extensions. Panic calls terminate the observable computation. CHECKED arithmetic models compare the panic predicate with mathematical overflow, independently of the Option representation discrepancy. The i64 multiplication proof combines concrete stack execution for factor two with a general integer proof using the modular product equation and truncating quotient predicate. Ordinary division and remainder use the selected machine primitive on the defined path.
- `casts.py` covers integer resizes, Rune scalar rejection, binary64 bounds and saturation, and wrapping by significand reduction. The BCHIR wrapping proof uses the low bits of the exact integral magnitude for exponents at least 52, which also models exact representable Int64 and UInt64 conversions in that range.
- `analysis.py` checks soundness of definite comparison and index conclusions, ranked intervals and possible-bit masks, plus constant and same-operand rewrites. Unknown interval outcomes are allowed.
- `layout.py` covers both constructor orders, non-null payloads, and canonical zero-initialized None storage. Struct niches assume the eligible managed reference is in the first word. The ABI checks use non-Darwin, non-MinGW data layouts, packed and unpacked records with variable byte and i64 arrays, Wasm struct and tuple field steps, and VArray strides 1, 2, 4 and 8. Record prefix bounds leave room for allocation and alignment. VArray size and offset tests include rejection at address-space overflow.
