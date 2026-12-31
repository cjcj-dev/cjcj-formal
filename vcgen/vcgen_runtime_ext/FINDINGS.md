# Runtime helper boundaries

These are local counterexamples to stronger properties on unrestricted inputs. None establishes a failure on a reachable public call path. Several expose caller preconditions or deliberate field truncation. The anchored proofs concern narrower properties and all use the original implementation.

## rt_eh

| Source and symbol | Concrete SAT observation | Recommended change |
|---|---|---|
| `packages/rt_eh/src/demangle_text.cj:78` · `dmAlloc`, lines 80–81 | With 512 bytes used, capacity 1024 and a request of 18446744073709551615 bytes, rounding adds 7 modulo 2^64. The rounded size becomes zero and the overflow branch is missed. | Check the unrounded request against remaining capacity before addition. Maintain the invariant that used never exceeds capacity. |
| `packages/rt_eh/src/demangle_text.cj:69` · `dmStr`, line 70 | Offset 8 and length 4294967296 pack to an offset of 9 and a length of zero. The length spills into the upper field. | Require both arguments to fit 32 bits before packing. Reject out-of-range values if callers cannot guarantee this. |

The public `ehDemangle` entry in `packages/rt_eh/src/demangler.cj:1120–1130` caps the input length at 0x3fffffff and the effective capacity at 0xfffffff8. The allocation witness exceeds those limits. The `dmStr` proof checks round-trip packing within the 32-bit field domains.

## rt_mem and rt_sched

| Source and symbol | Concrete SAT observation | Recommended change |
|---|---|---|
| `packages/rt_mem/src/raw_ptr.cj:57` · `RawAddr.alignUp` and `:67` · `RawAddr.alignDown` | Address 1 and alignment 3 give 1 in both directions. For address 18446744073709551615 and alignment 8, aligning up wraps to zero. | Require a nonzero power of two. If monotonic alignment is required, check the remaining headroom before rounding up. |
| `packages/rt_mem/src/raw_ptr.cj:77` · `RawAddr.isAligned` | Address 1 and alignment 3 return true despite a remainder of 1. | Document or enforce the power-of-two domain for the mask test. |
| `packages/rt_sched/cjthread.cj:215` · `alignDownU64` and `:224` · `alignUpU64` | Address 1 and alignment 3 also give 1 for both helpers. Aligning the maximum UInt64 up to 8 wraps to zero. | Apply the same alignment precondition and check overflow if a nonwrapping address is needed. |

The source explicitly enables wrapping. The RawAddr laws prove divisibility and modular distance on the power-of-two domain. They do not promise a monotonically increasing address at the top of the address space.

## rt_net

| Source and symbol | Concrete SAT observation | Recommended change |
|---|---|---|
| `packages/rt_net/src/sock_core.cj:114` · `netSockHandleMake` | File descriptor 7, network type 64 and handle type 67108864 pack to 7. Both type fields truncate to zero. | Preserve the declared enum ranges at call sites or reject out-of-range types before packing. |
| `packages/rt_net/src/iouring_ring.cj:49` · `ioUringPackUserData` | Tag 1, generation 67108864 and slot 7 yield generation zero despite the nonzero-generation convention at lines 29–32. | Keep generation in 1 through 0x03ffffff. Enforce that precondition at any independent entry to the packer. |

The packers implement fixed-width fields. The socket example uses values outside the declared enums. The ring's drain initializer already maps zero to one at line 108, and the independent `ioUringNextGen` proof checks that generation advancement skips zero.

## Other packages

No additional discrepancies were established in `rt_api`, `rt_asm`, `rt_diag`, `rt_loader`, `rt_obj`, `rt_sync`, `rt_sys`, `rt_wasm`, `rt_zgc` or `rt_zgc_cycle` within the checked properties.
