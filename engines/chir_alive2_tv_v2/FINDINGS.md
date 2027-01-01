# CHIR translation findings

Compiler `Cangjie Compiler: 0.0.10 (cjcj)`

SHA-256 `48c58da635f29c965100ca3df1fbf384b2dd779ee2e712634f28ea53c433ca10`

Z3 proved 165 of 165 refinements on unmodified compiler output. Each function has a raw to optimized CHIR check and an optimized CHIR to finalized LLVM check. The 11 loop functions also have checks after LLVM mem2reg promotion.

No compiler discrepancy was detected within the modeled scope. The checks cover return bits, escaping exception classes, definedness and complete exploration. See [README.md](README.md) for assumptions.

## Negative controls

Z3 rejected 33 of 33 planted target mutations. The edits and SAT models are in [report.json](report.json). These counterexamples concern intentionally changed code.
