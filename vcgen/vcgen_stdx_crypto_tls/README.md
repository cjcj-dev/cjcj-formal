# vcgen_stdx_crypto_tls

1,125 contracts for stdx symbols that no installed cjcj-formal suite anchors: crypto, net/tls, and the remaining uncovered native code.

```sh
python3 run.py                                # replay every proof and mutant
python3 findings.py                           # witnesses for FINDINGS.md
python3 ../../scripts/check_source_anchors.py  # source anchors of every suite
```

## What a pass means

- Each contract was generated from the current source and frozen in `contracts.json`. A pass shows that the source still refines that contract, and that a real mutant violates it.
- The contracts detect changes. They do not independently show that the original code is correct.
- Two groups go further: six constant-time and byte-loading helpers are checked against handwritten laws, and some native contracts also prove non-null dereferences or no leaked allocation.
- Calls are modelled as uninterpreted ordered effects. Cryptographic primitives, threads and OpenSSL are outside the model.
- Every solver call has a 5000 ms limit. An unknown result fails the suite.

## Not included

- `held_back.json`: 41 proven contracts. 26 symbols are already anchored by TLA+ or CBMC suites. The other 15 are primary constructors that `check_source_anchors.py` cannot match under the name the coverage engine requires.
- `uncovered.json`: 21 bodies with no contract, each with its reason.
