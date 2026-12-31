# Source findings

## HTTP pool configuration accepts zero preheated workers

The comment for `ServicePoolConfig.preheat` in `src/stdx/net/http/server.cj:37` specifies a minimum of one. The default constructor arguments at lines 41–48 use the constants in `src/stdx/net/http/constants.cj:53–55`, including a default preheat of zero.

| Validation site | Lower and upper bounds |
|---|---|
| `Server.init` in `src/stdx/net/http/server.cj:526–531` | `0 <= _servicePoolConfig.preheat && _servicePoolConfig.preheat <= _servicePoolConfig.capacity` |
| `CoroutinePool.init` in `src/stdx/net/http/coroutine_pool.cj:268–271` | `0 <= preheatSize && preheatSize <= capacity` |

**Z3 returned SAT** for the original defaults, both sets of validation predicates and a preheat below the documented minimum. The model gives `capacity = 2000000`, `queueCapacity = 2000000`, `preheat = preheatSize = 0`. Both capacities are positive. Each lower-bound test accepts zero. The preheat loop in `coroutine_pool.cj:288` has no iterations at zero.

This establishes a documentation mismatch. The two guard chains were tested on the same values independently. The default server path can bypass creation of a custom pool. No execution failure follows from this witness.

**Recommended fix** — Document the range as zero through capacity inclusive and explain that zero disables preheating. Keep a regression test for both endpoints. The counted VCs verify the implemented inclusive range. This separate witness tests the comment against the original code and contributes no mutant or coverage credit.

## Other packages

No other discrepancy was confirmed among the remaining declarations. A killed implementation mutant demonstrates sensitivity to an edit. It provides no evidence of a defect in the original source. The local bounds and allocation checks assume the input domains described in the models.
