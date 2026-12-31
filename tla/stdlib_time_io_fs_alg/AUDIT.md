# std.time, std.io and std.fs algorithm checks

Run `python3 run_stdlib_time_io_fs_alg.py` from this directory. The runner
reads the sibling `wt_009_stdlib` checkout or `STDLIB_ROOT`. It uses the Z3
executable, Python bindings or shared library. TLC runs when a launcher or
Java and `tla2tools.jar` are available. `JAVA` and `TLA2TOOLS_JAR` select
explicit installations. All TLC state and counterexample files are temporary.

These are source-derived models. Anchors check the correspondence with the
checkout. The suite does not execute Cangjie or call a clock or filesystem
to determine the modeled results.

## What the checks establish

* TLC and Python BFS exhaust three independent clients with a two-byte
  cache, a four-byte data limit and seeks up to position five. Input reads
  consume the cache or bypass it. The output sink is a ByteBuffer, whose
  writes append and whose seek changes the read cursor. The reference
  realizes writes eagerly. A chain includes leading, interior and trailing
  empty components. Allocation, concurrent callers, external aliases and
  exceptions from a backing stream are outside the model. Both checkers
  must reject each of five deliberately incorrect transitions.
* Z3 checks satisfiable premises and an unsatisfiable negated claim, with a
  15,000 ms timeout per query. Mutations must have counterexamples. Unknown
  results fail the run. ISO week-year, week and weekday together identify a
  day. The inverse uses the Monday of the week containing January 4. The
  independent Python reference checks a complete Gregorian cycle and
  selected signed years.
* Duration uses mathematical nanoseconds with signed 64-bit seconds.
  The internal one-step helper assumes a nanosecond argument in
  [-1,000,000,000, 2,000,000,000). The checks cover integer normalization,
  addition, subtraction, multiplication guards and unit conversion.
  MonoTime assumes nonnegative samples and checks ordering under valid
  arithmetic. Native clock behavior, time zones and floating point are
  outside the proof.
* The path proof works by induction on components with stable root and
  separator handling. The first pass preserves a canonical stack. Replaying
  its prefixes reproduces each cell. Concrete tests exercise POSIX byte
  scanning and ordinary Windows drive and UNC roots. Device prefixes are
  excluded. The relative join law constructs a relative operand from a
  shared prefix of two normalized paths. The stdlib exposes isRelative
  and join, with no relativeTo method.

## Reproducible findings

`[FIND]` reports a source-model counterexample without failing the suite.

* At `stdlib/libs/std/core/duration.cj:589` and `:591`, getResult subtracts
  nanoseconds from an Int64 limit expressed in the target unit. It can
  reject representable positive and negative millisecond and microsecond
  values. The runner prints exact canonical inputs and results.
* At `stdlib/libs/std/fs/path.cj:397`, Windows normalizedPath treats a colon
  at byte one after a root slash as a volume marker. For the lexical string
  `/./:x` the first pass yields `.\\:x` and the second yields `:x`.
  This changes root interpretation. The finding concerns raw strings
  accepted by Path and makes no claim about legal Windows filenames.
