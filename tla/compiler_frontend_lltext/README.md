# FrontendLltext

Run from any directory with Python 3 and the Z3 Python bindings.

~~~sh
python3 /tmp/wave18_formal/compiler_frontend_lltext/run_compiler_frontend_lltext.py
~~~

The compiler root defaults to `/root/cj_build/wt_010_cjcj`. Use CJCJ_ROOT or pass
--cjcj PATH to override it. The flag takes precedence. The suite only reads
source text. It runs no compiler, plugin, assembler or backend. TLC uses the
cached JRE and jar under /tmp/npt_tlc_dl when available. JAVA and TLA2TOOLS_JAR
can select installed tools. Each TLC run uses a private directory here which is
removed on exit. If TLC is unavailable, the runner prints a skip and still
requires BFS, source checks and SMT.

## What the results mean

* The frontend model covers initialization, the 15 indexed stage calls, all
  inclusive stops, the full-pipeline sentinel and the native, CHIR output,
  emit-only and CJO tool paths. Lowering moves CHIR before SAVE_CJO, including
  a request ending at SAVE_CJO. Closing the plugins precedes the external tool
  tail. Stage calls count even when an incremental or CJD override does no work.
* The strict contract stops on a false return or an error diagnostic. Source
  checks and separate Z3 queries distinguish that contract from RunPipeline's
  Boolean guard and ExecuteCompile's result accumulation. A failed codegen can
  trigger a save even though the final result is false. Some diagnostics can
  propagate through recovery stages before full sema rejects them.
* TLC and Python explore the frontend, byte and metadata models independently.
  The finite byte alphabet has 17 representatives and the length bound is two.
  Metadata starts at node 1 of every three-node graph with one nullable edge
  per node. The model checks first-reference numbering, queue growth, cycles,
  closure and successful reset. Failure during printing is a separate witness.
  Five mutations must violate their designated invariants in both engines.
* Z3 checks negated properties with a 15,000 ms timeout per query. The finite
  frontend unrolling includes every stage. Byte proofs use structural induction.
  The empty list or closing quote ends decoding. For an arbitrary encoded tail
  that decodes to its input, decoding one more literal or hex escape restores
  the new head and the same tail. Legal plain suffixes decode unchanged. The
  injectivity step assumes equal encoded tails imply equal original tails and
  checks both constructors, including the identifier delimiters. These are
  byte-level properties, independent of which names LLVM accepts.
* Python additionally checks every byte word through length two, representative
  IR headers, linkage and calling-convention placement, attributes, memory
  effects, constants and metadata. The source bindings check declarations,
  selected expressions, dispatch targets and tables. They do not establish
  equivalence between the complete Cangjie implementation and the models.

[SMT] means UNSAT for the negated theorem. [CONTROL] means an expected SAT
witness. [NEG] identifies a caught mutation. [FIND] reports a source-level
counterexample or loss of information with paths relative to the selected
compiler root. These include model values constructible through lltext's public
API even if the ordinary driver never uses them. Findings leave the exit status
unchanged. Broken bindings, failed checks, unknown solver results or missed
controls fail the run. The bundled verification.txt records the default run.
