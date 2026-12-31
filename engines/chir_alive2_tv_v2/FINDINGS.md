# Wave 31 findings

Compiler `Cangjie Compiler: 1.2.0-alpha.20260721165458 (cjcj)`

SHA-256 `d18946181daf87af1ff1e6cf5d0383ecd5a2e189c45e518b5fe872777d14b45e`

Z3 proved 165 of 165 refinements on unmodified compiler output. Each function has a raw to optimized CHIR check and an optimized CHIR to finalized LLVM check. The 11 loop functions also have checks after LLVM mem2reg promotion.

No compiler discrepancy was detected within the modeled scope. The checks cover return bits, escaping exception classes, definedness and complete exploration. See [README.md](README.md) for assumptions.

## Negative controls

Z3 rejected 33 of 33 planted target mutations. The edits and SAT models are in [report.json](report.json). These counterexamples concern intentionally changed code.
