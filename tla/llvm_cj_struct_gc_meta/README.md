# LLVM Cangjie aggregate and GC metadata checks

Run from this directory with Python 3 and `z3-solver`.

```sh
./run_llvm_cj_struct_gc_meta.py
./run_llvm_cj_struct_gc_meta.py --llvm /root/cj_build/wt_010_llvm
LLVM_ROOT=/root/cj_build/wt_010_llvm ./run_llvm_cj_struct_gc_meta.py
./check_llvm_cj_struct_gc_meta_smt.py
```

The command-line path takes priority over `LLVM_ROOT`. The default checkout is
`/root/cj_build/wt_010_llvm`. The runner reads LLVM sources, validates anchors,
and compares the DWARF register tables with the SMT model. It never builds
LLVM or runs generated machine code. TLC uses the jar and JRE under
`/tmp/npt_tlc_dl`, with system Java as a fallback. Temporary files stay in
this directory. A missing jar or Java produces an explicit `[SKIP]`.

## What a pass establishes

* TLC and Python independently explore five native ABI cases, two function
  map formats, arbitrary leaf visitation order, and all permutations of four
  body records. The model uses one packed object and a representative frame
  per ABI. It checks root membership, descending stack slots, save/restore,
  method ownership, and descriptor and map layout. Both searches must agree
  on generated and distinct counts. Each of eight deliberately faulty models
  must violate its designated invariant.
* Python compares cursor-based bitmap construction with an indexed layout
  walk on 432 cases, including nested arrays, tail padding, and AS0 fields.
  The stack checks cover 31-bit chunks before run-length encoding and raw
  64-bit chunks.
* Z3 checks satisfiability of each domain, then looks for a violation with
  a 15,000 ms timeout per check. A proof requires UNSAT, a negative control
  requires SAT, and UNKNOWN fails. The symbolic properties cover arbitrary
  byte offsets and field steps within the domains below. The source anchors
  check correspondence at selected expressions and symbols. They do not
  establish semantic equivalence of the C++ implementation to the models.

## Domains and exclusions

Method records assume one emission per definition, distinct live Function
objects and distinct assembler symbols. COMDAT takes priority over cjinit.
Both V3 displacements use the entry start. A function has nonzero size fitting
u32, signed differences fit i32, and absolute fields fit their target width.
Descriptors use an aligned section base and a 32-byte stride on ELF/COFF or
40 bytes on Mach-O. The finite model uses logical section positions, without
modeling linker placement or COMDAT selection.

Heap and stack aggregates have fixed layouts. Pointer size and alignment agree
and are 4 or 8 bytes. Only final AS1 leaves must be word aligned. Outer packed
offsets may be unaligned. The SMT bound on byte size keeps the 32-bit bitmap
ceiling representable. The native stack-pointer query tracks both address
spaces, while the GC map marks only AS1. This checkout implements the Cangjie
SROA guard in `Transforms/Scalar/SROA.cpp` and the bitmap walker in
`IR/CJStructTypeGCInfo.cpp`. There is no separate CJStructOpt pass here.

The frame model uses fixed, word-addressable spill locations, known ABI
directions for magnitude decoding, signed 32-bit stack offsets, and frame
sizes below 2 GiB. It excludes dynamic realignment, funclets and scalable
slots. Frame and return-poll checks cover the indicated arithmetic and
register policies, without simulating the runtime unwinder.

## Reading diagnostics

`[FIND]` identifies source-level counterexamples or contract gaps under the
printed conditions. Locations are resolved against the selected checkout.
These include inputs whose production by the Cangjie frontend has not been
established. A finding does not fail the suite. In particular, descriptor
ownership via Function pointers is distinct from ELF stack-map COMDAT
selection by symbol spelling. Likewise, correct field offsets cannot repair
a mismatched alloca index in a mixed statepoint.

`[NEG]` denotes an expected counterexample. A surviving mutation, a missing
anchor, an unexpected solver result, or a TLC failure returns a nonzero exit
status.
