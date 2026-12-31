# Step C-TV1 findings

Z3 proved 59 of 59 raw -O0 to optimized -O2 CHIR refinement obligations. It checked 45 distinct reachable raw CFG branches, 47 optimized CFG branches and 9 raw array index checks. These counts exclude repeated loop visits.

## Unmodified compiler output

No real misoptimization was found in this corpus. This result covers the modeled CHIR functions and their legal inputs. It does not establish correctness of all optimizer passes or native code.

## Planted bugs

Z3 caught 16 of 16 mutations. Each mutation changes a fresh copy of a decoded optimized function. The report contains every input model and both outcomes.

| Control | Function | Before | Mutated |
|---|---|---|---|
| elide_bounds | rawRead | bounds | unsafe unchecked read |
| unsigned_order | order | return -1 | return 0 |
| hoist_division | safeDiv | return 0 | division exception |
| drop_exception | liveTrap | overflow | return 127 |
| fold_branch | clamp | return 19 | return -5 |
| false_range | incMax | overflow | return -9223372036854775808 |
| wrapping_to_throwing | roll | return 0 | overflow |
| shift_mask | shiftLeft | overshift | return -21 |
| wrong_remainder | rest | return 16384 | return 0 |
| constant_fold | constFold | return 4717614434662916500 | return 4043669515425357000 |
| enum_switch | colorId | return 0 | return -1 |
| option_fallback | choose | return 0 | return 1 |
| short_circuit | shortAnd | division exception | return False |
| reverse_index | reverseBce | return 0 | unsafe unchecked read |
| xor_to_or | xorTwice | return -137438953473 | return 0 |
| min_div_neg | divNeg | division exception | return -9223372036854775808 |

## Evidence

See report.json for compiler identity, SHA-256 digests, stage names, per-visit edge correspondences and Z3 models. Every saved query was replayed with the Z3 executable. See README.md for the model and limits.
