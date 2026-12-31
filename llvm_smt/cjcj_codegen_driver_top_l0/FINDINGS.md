# Wave 31 · cjcj code generation, driver and frontend

Four source-level defects produced six SAT witnesses. The runner reports them as
`[FIND]` separately from the 43 proved properties and 76 rejected mutants. A
successful run requires all six discrepancies to reproduce on this snapshot.
Review the models and expected witnesses when the source changes.

## 1. An ordinary ELF member can be skipped as archive metadata

`packages/driver/src/DriverLLVM.cj:147-150` specifies rejection of native
members. At `packages/driver/src/DriverLLVM.cj:191-205`, the nine-byte prefix
`__.SYMDEF` alone exempts a member from the bitcode check. At least one other
member must pass the magic check for the archive to be accepted.

I used these commands in a scratch directory to make two archives with the
same member contents.

```sh
echo 'define i32 @f() { ret i32 1 }' | llvm-as -o ok.bc
echo 'int g(void) {return 2;}' | clang -xc -c - -o native.o
cp native.o __.SYMDEFfoo.o
ar rcS mixed.a ok.bc native.o
ar rcS prefix.a ok.bc __.SYMDEFfoo.o
```

The extracted function returned **false** for `mixed.a` and **true** for
`prefix.a`. The second header started at byte 1428, the 952-byte ELF payload
ended at 2440, and the accepted bitcode count stayed at one. The name field
was `__.SYMDEFfoo.o/` followed by a space. The Linux whole-program
devirtualization input check relies on this predicate at
`packages/driver/src/Linux_CJNATIVE.cj:221-225`. This demonstrates a false
classification. No downstream miscompilation was tested.

A fix should recognize complete archive index names after format-specific
normalization. Keep a regression test with the same ELF bytes under both names.

## 2. A truncated archive can pass the final padding check

At `packages/driver/src/DriverLLVM.cj:187-190` the size check covers the
payload. At `packages/driver/src/DriverLLVM.cj:206-209` the cursor advances
to the next even byte without checking that the pad exists. The loop at
`packages/driver/src/DriverLLVM.cj:167` stops even if the cursor overshoots.

```sh
printf 'BC\300\336\0' > odd.bc
ar rcS padded.a odd.bc
head -c 73 padded.a > truncated.a
```

Both files returned **true** in the extracted function. The truncated input
has an 8-byte signature, a 60-byte header, and a 5-byte payload. The cursor
advances from 73 to 74 with only 73 bytes available. This fixture deliberately
uses a magic-only payload to isolate the framing check. The helper at
`packages/driver/src/DriverLLVM.cj:121-130` checks four magic bytes.
Require the rounded member end to be within the archive before continuing.

## 3. Direct CJD option comparison loses repeated prefixes

`packages/parse/src/ParseType.cj:126-151` records repeated prefixes in
one node with `questNum` and a base component. The semantic conversion at
`packages/frontend/src/MergeAnnoFromCjd.cj:205-221` constructs that many
layers. The direct comparison at
`packages/frontend/src/MergeAnnoFromCjd.cj:388-396` consumes only one layer
before comparing the base component. The primitive branch at
`packages/frontend/src/MergeAnnoFromCjd.cj:411-419` rejects a remaining enum.

| Direct CJD syntax | Right semantic type | Expected | Observed |
|---|---|---|---|
| `?Int64` | `Option<Int64>` | true | true |
| `??Int64` | `Option<Int64>` | false | true |
| `??Int64` | `Option<Option<Int64>>` | true | false |

This can change which function signature matches during annotation merging.
See `packages/frontend/src/MergeAnnoFromCjd.cj:505-516` for the parameter and
return checks. Consume exactly `questNum` core-option layers, rejecting zero
or a missing layer, then compare the component. Alias arguments have a
separate semantic path at `packages/frontend/src/MergeAnnoFromCjd.cj:323-327`.

## 4. Direct CJD VArray comparison depends on literal spelling

`packages/parse/src/ParseType.cj:271-283` parses the length as a literal.
`packages/ast/src/ExprNodes.cj:1120-1125` keeps the token spelling.
`packages/frontend/src/MergeAnnoFromCjd.cj:223-233` interprets that spelling
as a checked integer, but `packages/frontend/src/MergeAnnoFromCjd.cj:397-410`
compares the spelling with the decimal rendering of the right-hand length.

Against `VArrayTy(Int64, 2)`, the extracted comparison accepted
`VArray<Int64, $2>` and rejected both `VArray<Int64, $0x2>` and
`VArray<Int64, $0b10>`. All three denote the same size. The alias tests at
`packages/frontend/src/MergeAnnoFromCjd_test.cj:225-229` also expect all
three spellings to match. Reuse the checked integer conversion for direct
comparison and compare numeric sizes.

## Evidence and limits

The compiler source root was `/root/cj_build/wt_010_cjcj`. For the isolated
checks I compiled the unchanged archive predicate and magic helper with a
small filesystem adapter, and the unchanged option, VArray and primitive
match arms with minimal syntax and semantic type stand-ins. The probes used
`cjc 1.1.0-beta.25` outside the repositories. They exercise the relevant
branches in isolation. No full compiler build, annotation merge or link was run.

The coverage report prints only the first 50 compiler-wide L0 rows. Ten
belong to the three requested packages. I used its sibling
`symbol_coverage.py` with the same 183 manifests and evidence, restricting
the inventory to those packages and applying its `top` ordering by descending
decision count, then path, line, column and qualified name. The first 35
span 24 codegen, 8 driver and 3 frontend declarations with 1,370 decision
points. Rank 35 has 28 points and rank 36 has 27. The Linux and macOS
implementations in `packages/driver/src/ToolFuture.cj:543` and
`packages/driver/src/ToolFuture.cj:688` share a signature and have distinct
line anchors and model names.

Run `python3 /tmp/wave31_formal/cjcj_codegen_driver_top_l0/run.py` with
Python and `z3-solver`. Each declaration has a SHA-256 digest of its source
line range in `anchors.json`. Dispatch models read selected tables and
constants directly. Other models transcribe selected branches, using
mathematical integers for counts and offsets assuming no machine overflow,
bit-vectors for machine operations and a symbolic array for overlapping
copies. Bounds include two dynamic GEP steps, two competing split parts,
two kqueue events, three scalar leaves and single-digit decimal VArray sizes.
Each proof checks domain satisfiability, then requires UNSAT for a contract
violation and SAT for every corresponding mutant on that same domain. Unknown
and timeout results fail the run. The five-second timeout applies to every
solver. Decision counts rank the targets and do not measure proved branches.
