# AArch64 / Win64 ABI and target metadata audit

Run: `python3 run_compiler_codegen_aarch64_win64.py`. Without z3 the runner prints
`NO SMT PROOF RAN` and still exits 0 for the remaining checks; read that line, not only the status.
The local z3 lives in the git-ignored `.deps/` (`python3 -m pip install --target .deps z3-solver`).

## Findings

1. **[FIND] confirmed rule mismatch**, `packages/codegen/src/ArenaCGCFunctionType.cj:89`.
   On x86-64 SysV only Bool is marked extended. Clang marks 8/16-bit integers signext/zeroext, and
   its callee reads the full 32-bit register. Shown with Clang and hand-written IR, not by compiling
   a Cangjie program. Win64, AAPCS64 and Apple arm64 agree with Clang.
2. **[FIND] latent**, `packages/codegen/src/ArenaCGCFunctionType.cj:75`. AArch64 Windows is
   classified as SysV. The triple parses, but it is not one of the 11 platforms.
3. **[FIND] unconfirmed reachability**, `packages/codegen/src/ArenaCGCFunctionType.cj:496`.
   Zero-size members are skipped, so `{Float32, [0 x Float32]}` counts as an HFA; Clang passes it in
   x0. Sema models zero-length VArray (`FFI/CFFICheck.cj:136`); whether a `@C` struct written
   in source can reach codegen with one was not tested.

No defect found in Win64 classification, stack-grow consistency, COMDAT or gcflags sections.

## Limits

- The proofs cover rules transcribed from the source, not the compiled binary. Anchors detect drift.
- Shadow space, XMM6-15 and Darwin packing/variadic slots are enforced by LLVM. They are proved as
  spec lemmas and checked on Clang output; there is no cjcj source line for them.
- HVA vector members are not modelled: `Homogeneous` accepts only half/float/double.
- The 11-platform table is a reading of the task text; no canonical list was found.
- LSDA and funcmap emission were not audited.
