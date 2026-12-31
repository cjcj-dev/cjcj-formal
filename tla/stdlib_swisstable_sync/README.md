# Stdlib collections and synchronization

Run `python3 run_stdlib_swisstable_sync.py` from this directory. Python 3
and the `z3-solver` package are required. The SMT checker also looks for a
suite-local install in `.tools/`. To install it there on a fresh checkout,
run the following from this directory.

```sh
mkdir -p .tools
TMPDIR="$PWD/.tools" HOME="$PWD/.tools" python3 -B -m pip install --no-cache-dir --no-compile --target .tools z3-solver
```

Set `TLA2TOOLS_JAR` and optionally `JAVA` to select TLC. The runner also
looks in standard locations and in the local unpacked TLC distribution.
With no jar it reports a skip. With a jar it requires a successful TLC run
and exact agreement with Python's distinct-state counts for each module.
Each negative control must produce its designated violation. JVM temporary
files and generated traces stay in a disposable directory under the suite.
No stdlib build, source parsing, scheduling, or native thread execution is
part of the checks. The repository anchor checker can validate the source
references separately.

## Verification scope

* **HashMap** uses capacities 8 and 16, three fixed entries and four mutable
  keys. The search exercises wraparound, tag and full-hash collisions,
  home swap, backward shifting, free-list reuse, growth and reserve.
  The checkout probes one byte at a time and leaves zero ctrl tombstones
  (`hash_map.cj:3045`). An empty byte terminates a miss. The grouped SMT
  cases batch that same sequence into widths 8 and 16 as a separate
  arithmetic exercise. They assume masked wraparound and a partial group
  for capacity 8. The probe proof uses the distance to an empty slot or a
  known live target and assumes stable hashes and no concurrent mutation.
* **ArrayList** checks append, removal and reserve up to logical size 18
  from capacities 0, 1 and 16. Z3 checks the signed bounds separately.
* **ConcurrentHashMap** projects a 16-to-32 split onto two stripes and
  three keys. It checks logical lookup, migration reports, failed migration,
  publication rollback and a reentrant view that can move to the successor.
  Stripe-protected updates and completed reports are atomic steps. The
  abstraction checks visibility at state boundaries, without proving full
  read linearizability or modeling allocator behavior.
* **Sync** uses three threads and depth two for ownership, monitor wait
  and reacquisition, and fair and nonfair reader/writer admission. Native
  wait is assumed to release and restore recursion depth. The semaphore
  has two consumers, an independent releaser and initial counts 0 through 2.
  These are bounded safety checks without starvation or memory-model claims.

Each Z3 query has a 15,000 ms timeout. A proof requires a satisfiable
domain and an unsatisfiable negated claim. A `[FIND]` records a concrete
arithmetic witness and its source location. The two very large concurrent
map witnesses depend on reaching the given count or capacity, which these
checks do not establish. The lock witness requires 2^32 write acquisitions
without an intervening release. No such allocation or loop is run.
