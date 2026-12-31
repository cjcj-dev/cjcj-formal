# Wave 36 source findings

The following SAT witnesses concern the original checkout. Run `python3 findings.py` to replay them separately from the negative controls. Each witness checks the indicated local transition or width under concrete inputs. A caller-contract boundary, a conditional race or a capacity limit does not establish a reachable compiler failure. Checked arithmetic may throw instead of silently truncating. The proofs in `run.py` cover the narrower properties stated in each pair.

Diagnostics and the source manager are in basic. There is no separate diag package in this checkout. The interner, arenas and bitsets are in ast. No additional discrepancy was found in the modeled codegen union-find transitions or the lex token-kind table. File-blind Position equality is intentional for line and column ordering. Findings identify places where that relation or a lossy hash can affect an identity-sensitive caller.

## 1. Wide coordinates alias in macro maps

- `packages/basic/src/Position.cj:219 (Position.Hash32)`
- `packages/basic/src/Position.cj:223 (Position.RestorePosFromHash)`
- `packages/basic/src/MacroCallDiagInfo.cj:184 (MacroCallDiagInfo.MapPos)`
- `packages/basic/src/MacroCallDiagInfo.cj:80 (DescPositionMap.put)`
- `packages/macro/src/MacroProcess.cj:288 (RefreshTokensPosMap)`

The current-file path uses a 32-bit hash as an identity and floor key. Two different tokens in the same file overwrite one entry. The inverse also loses row bits.

Z3 SAT counterexample `row1=1, row2=65537, column=1, sharedKey=65537`.

Recommended fix — Key the ordered map by full row and column. Include file identity where the map spans files.

## 2. File and line overlap in macro interval keys

- `packages/basic/src/Position.cj:215 (Position.Hash64)`
- `packages/basic/src/DiagnosticEngine.cj:1543 (DiagnosticEngine.RegisterMacroCallDiagInfo)`
- `packages/basic/src/DiagnosticEngine.cj:1533 (DiagnosticEngine.FindMacroCallInfo)`

The interval search uses a lossy XOR hash for ordering and identity. Even two inline positions from distinct files can compare as the same key.

Z3 SAT counterexample `file1=1, row1=1, file2=3, row2=131073, column=1, key=4295032833`.

Recommended fix — Use file-partitioned ordered triples with CompareFileLineCol and explicit end bounds.

## 3. Wide arithmetic can exceed Int64 before packing

- `packages/basic/src/Position.cj:180 (Position.addColumns)`
- `packages/basic/src/Position.cj:186 (Position.subColumns)`
- `packages/basic/src/DiagnosticEngine.cj:100 (MakeRange)`

Coordinate storage handles the full signed domain, but a foreign range end requests one extra column. Subtraction at Min has the same arithmetic hazard.

Z3 SAT counterexample `beginFile=1, endFile=2, column=9223372036854775807, width=1, requested=9223372036854775808, minimumMinusOne=-9223372036854775809`.

Recommended fix — Check the addition or subtraction before construction and return a range error. Compute relative deltas first when rebasing.

## 4. Position subtraction admits negative file differences

- `packages/basic/src/Position.cj:166 (Position.-)`
- `packages/basic/src/Position.cj:170 (Position.SubAssign)`
- `packages/basic/src/Position.cj:150 (Position.+)`
- `packages/basic/src/Position.cj:156 (Position.AddAssign)`

Component arithmetic does not check unsigned file bounds. The subtraction constructor also defaults the current-file flag while SubAssign preserves it.

Z3 SAT counterexample `left=1, right=2, fileDifference=-1`.

Recommended fix — Define file arithmetic explicitly, check representability and make the flag behavior consistent for both subtraction forms.

## 5. Non-ARM range hash ignores the entire end

- `packages/basic/src/DiagnosticEngine.cj:74 (Range.Hash)`

This is a collision concentration risk. Equality still compares both endpoints. All six terms in this branch use the begin position.

Z3 SAT counterexample `beginColumn=1, endColumn1=2, endColumn2=3, sharedBegin=file 1 row 1, sharedHash=1103823438081`.

Recommended fix — Use both endpoints in the hash combiner.

## 6. ARM range hash addition exceeds UInt64

- `packages/basic/src/DiagnosticEngine.cj:26 (HashForPosition)`
- `packages/basic/src/DiagnosticEngine.cj:69 (Range.Hash)`

The local sum can exceed the machine width. This hash helper lacks an explicit wrapping annotation. The overflow mode determines whether the invocation traps.

Z3 SAT counterexample `file=1, row=1, beginColumn=1, endColumn=17592186044415, sum=18446744076430376698`.

Recommended fix — Use explicit wrapping arithmetic within the hash helper.

## 7. Unknown source ID acquires a synthetic JSON span

- `packages/basic/src/SourceManager.cj:312 (SourceManager.IsSourceFileExist)`
- `packages/basic/src/SourceManager.cj:225 (SourceManager.GetSource)`
- `packages/basic/src/DiagnosticJsonFormatter.cj:95 (DiagnosticJsonFormatter.spanJson)`
- `packages/basic/src/DiagnosticJsonFormatter.cj:104 (DiagnosticJsonFormatter.fileJson)`

A missing ID returns true and GetSource falls back to the empty sentinel. At line 1 column 1 both byte offsets are valid on this empty buffer, so a synthetic location can render as an empty path and a real-looking zero-width span.

Z3 SAT counterexample `id=7, sourceCount=1, row=1, column=1, lo=0, hi=0`.

Recommended fix — Require membership and a real source before rendering a non-null path or byte span.

## 8. Sparse CJMP IDs fail the dense macro-file test

- `packages/basic/src/SourceManager.cj:274 (SourceManager.GetFileId)`
- `packages/basic/src/SourceManager.cj:299 (SourceManager.IsInMacroCallSourceFile)`

Adding a.macrocall with isCjmpFile set in a fresh manager registers a sparse file ID. The number of entries is not an upper bound on keys.

Z3 SAT counterexample `path=a.macrocall, id=3308721737, registered=True, size=2`.

Recommended fix — Keep the membership and suffix checks and remove the dense-ID test.

## 9. An occupied file ID can be replaced by another path

- `packages/basic/src/SourceManager.cj:271 (SourceManager.GetFileId)`
- `packages/basic/src/SourceManager.cj:276 (SourceManager.GetFileId)`
- `packages/basic/src/SourceManager.cj:212 (SourceManager.putSource)`

A manager with sentinel 0 and sparse key 2 chooses 2 for the next ordinary file. The old path can still point to that ID. This is a map-state witness, not a claim about a particular CJMP path producing 2. The public GetSources also exposes the mutable map.

Z3 SAT counterexample `occupied=2, size=2, allocated=2`.

Recommended fix — Allocate an unused nonzero key and check path ownership before replacing a folded ID.

## 10. Cross-file content request slices the first file

- `packages/basic/src/SourceManager.cj:327 (SourceManager.GetContentBetween)`
- `packages/basic/src/SourceManager.cj:336 (SourceManager.GetContentBetween)`
- `packages/basic/src/SourceManager.cj:348 (SourceManager.GetContentBetween)`

The inferred-file overload passes the first file ID. Ordering ignores file IDs. With both rows equal to 1, columns 1 and 2 select the first byte of buffer "a" even when the end belongs to another file.

Z3 SAT counterexample `beginFile=1, endFile=2, startOffset=0, endOffset=1`.

Recommended fix — Check endpoint file identity in the inferred-file overload and define any intentional remapping in the explicit overload.

## 11. Reset leaves the output cap exhausted

- `packages/basic/src/DiagnosticEngine.cj:1373 (DiagnosticEngine.Reset)`
- `packages/basic/src/DiagnosticEngine.cj:599 (CompilerDiagnosticHandler.EmitDiagnose)`
- `packages/basic/src/DiagnosticJsonFormatter.cj:199 (DiagnosticJsonFormatter.FormatDiagnosticCountToJsonString)`

Reset clears category counts and diagnostic buffers but retains both printed counters. Reusing the engine after hitting the cap suppresses the first new error and can leave printed counts above totals.

Z3 SAT counterexample `limit=1, oldPrinted=1, newErrors=0, newPrinted=1`.

Recommended fix — Reset both printed counters with the category state, or expose separate session-wide counters.

## 12. Standalone notes increase printed warnings

- `packages/basic/src/DiagnosticEngine.cj:584 (CompilerDiagnosticHandler.HandleDiagnose)`
- `packages/basic/src/DiagnosticEngine.cj:621 (CompilerDiagnosticHandler.EmitDiagnose)`

A directly submitted nondeferred note reaches the non-error branch even though only warnings increment the total warning count. This concerns standalone notes or hints, not nested notes.

Z3 SAT counterexample `severity=DS_NOTE, category=SEMA, warnings=0, printedWarnings=1`.

Recommended fix — Check DS_WARNING explicitly before incrementing the printed warning counter.

## 13. Previous-message dedup can suppress a higher severity

- `packages/basic/src/DiagnosticEngine.cj:457 (DiagnosticHandler.HasPrevDiag)`
- `packages/basic/src/DiagnosticEngine.cj:567 (CompilerDiagnosticHandler.HandleDiagnose)`

Two messages at the same file, row and column with identical text have the same previous key even if a warning precedes an error. The second call returns before error counting.

Z3 SAT counterexample `position=(1,1,1), firstSeverity=1, secondSeverity=0, messageId=7, errorsCounted=0`.

Recommended fix — Include severity and diagnostic identity in the key or let an incoming error supersede a warning.

## 14. Category dedup conflates distinct diagnostics

- `packages/basic/src/DiagnosticEngine.cj:232 (Diagnostic.==)`
- `packages/basic/src/DiagnosticEngine.cj:531 (CompilerDiagnosticHandler.SaveCategoryDiagnostic)`
- `packages/basic/src/DiagnosticEngine.cj:575 (CompilerDiagnosticHandler.HandleDiagnose)`

A new message passes the previous-key filter, but equal non-default ranges and severity in one saved category collapse distinct kinds or messages into a single set entry. This matters when the policy is to retain distinct errors.

Z3 SAT counterexample `range=file 1 row 1 columns 1..2, category=SEMA, severity=error, message1=4, message2=5, retained=1`.

Recommended fix — Include kind and message arguments in category equality and update the hash accordingly.

## 15. Nested enable can undo a hard disable

- `packages/basic/src/DiagnosticEngine.cj:1385 (DiagnosticEngine.SetDiagnoseStatus)`
- `packages/basic/src/DiagnosticEngine.cj:1430 (DiagnosticEngine.DisableDiagnose)`
- `packages/basic/src/DiagnosticEngine.cj:1442 (DiagnosticEngine.EnableDiagnose)`

SetDiagnoseStatus(false) followed by a balanced disable and enable leaves hardDisable true while enableDiagnose becomes true. HandleDiagnostic gates on the latter.

Z3 SAT counterexample `initialDepth=0, hardDisable=True, enabled=True`.

Recommended fix — Restore the previous enable state and keep the hard-disable gate authoritative at depth zero.

## 16. The error cap is a check followed by a separate increment

- `packages/basic/src/DiagnosticEngine.cj:599 (CompilerDiagnosticHandler.EmitDiagnose)`
- `packages/basic/src/DiagnosticEngine.cj:619 (CompilerDiagnosticHandler.EmitDiagnose)`
- `packages/basic/src/DiagnosticEngine.cj:1222 (DiagnosticEngine.IncreaseErrorPrintCount)`

Conditional on two concurrent calls sharing an emitter, both can pass before either increments. The body-worker buffering path avoids this schedule when replay is serialized.

Z3 SAT counterexample `limit=1, read1=0, read2=0, emitted=2`.

Recommended fix — Serialize emission or reserve a print slot under one lock before output.

## 17. Warning reads and writes use different locks

- `packages/basic/src/DiagnosticEngine.cj:1186 (DiagnosticEngine.IncreaseWarningCount)`
- `packages/basic/src/DiagnosticEngine.cj:1200 (DiagnosticEngine.GetWarningCount)`

Conditional on concurrent use, a prefix sum can combine different generations. With first error PARSE, read LEX at zero, add LEX then PARSE, then read PARSE at one. The observed vector never existed, even though its sum alone is possible.

Z3 SAT counterexample `observedLex=0, observedParse=1, states=(0,0) -> (1,0) -> (1,1)`.

Recommended fix — Read and write warning counts under the same mutex with a consistent lock order.

## 18. Explicit placeholder can overflow before the bounds check

- `packages/basic/src/DiagnosticEngine.cj:324 (Diagnostic.InsertArguments)`
- `packages/basic/src/DiagnosticEngine.cj:336 (Diagnostic.InsertArguments)`

An explicit decimal placeholder accumulates in Int64 before validating the argument index. This requires a malformed format template.

Z3 SAT counterexample `template=%9223372036854775808$s, prefix=922337203685477580, digit=8, requested=9223372036854775808`.

Recommended fix — Bound the accumulator by the argument count or check multiplication and addition before each digit.

## 19. Raw-string delimiter exceeds the native field width

- `packages/macro/src/TokenSerialization.cj:133 (TokenSerialization.GetTokensBytes)`
- `packages/macro/src/TokenSerialization.cj:158 (TokenSerialization.GetTokensFromBytes)`
- `packages/macro/src/TokenSerialization.cj:192 (TokenSerialization.GetTokensFromNativeBuffer)`

The UInt32 delimiter has no 16-bit representability guard. Checked narrowing can reject this value and wrapping loses the high bit. The worker format has a 32-bit field.

Z3 SAT counterexample `delimiter=65536, lowBits=0, wireWidth=16`.

Recommended fix — Reject oversized delimiters explicitly before encoding or version the native record to carry UInt32.

## 20. Token count and value length narrow before the frame size check

- `packages/macro/src/TokenSerialization.cj:115 (TokenSerialization.GetTokensBytes)`
- `packages/macro/src/TokenSerialization.cj:119 (TokenSerialization.GetTokensBytes)`
- `packages/macro/src/TokenSerialization.cj:215 (TokenSerialization.GetTokensBytesWithHead)`

Either collection size may exceed the UInt32 header width. The outer frame check occurs after encoding. This is a capacity boundary, not a claim that such allocations are common.

Z3 SAT counterexample `valueBytes=4294967296, largestField=4294967295`.

Recommended fix — Validate counts and the total encoded length before allocating or writing the payload.

## 21. Truncated token streams lack a remaining-length check

- `packages/macro/src/TokenSerialization.cj:145 (TokenSerialization.GetTokensFromBytes)`
- `packages/macro/src/TokenSerialization.cj:41 (readUInt32)`
- `packages/macro/src/TokenSerialization.cj:180 (TokenSerialization.GetTokensFromNativeBuffer)`
- `packages/macro/src/TokenSerialization.cj:47 (readNativeByte)`

A nonempty short count header reaches a four-byte read. Array indexing may throw. The native pointer reader receives no length. Declared record counts and string lengths are trusted as well. No invalid memory access was executed.

Z3 SAT counterexample `available=1, offset=0, needed=4`.

Recommended fix — Pass a bounded slice or length to each decoder and validate the complete next field before advancing.

## 22. Embedded NUL does not round-trip literally

- `packages/macro/src/TokenSerialization.cj:97 (readString)`
- `packages/macro/src/TokenSerialization.cj:76 (readNativeString)`
- `packages/macro/src/TokenSerialization.cj:121 (TokenSerialization.GetTokensBytes)`

Both readers expand a raw zero into backslash and digit zero, which also changes the derived end column. This may be intended normalization for token spelling.

Z3 SAT counterexample `inputByte=0, inputLength=1, outputBytes=5c 30, outputLength=2`.

Recommended fix — Specify the normalization at the ABI boundary or preserve the length-delimited bytes verbatim.

## 23. The compact token record omits the end position

- `packages/macro/src/TokenSerialization.cj:130 (TokenSerialization.GetTokensBytes)`
- `packages/macro/src/TokenSerialization.cj:163 (TokenSerialization.GetTokensFromBytes)`
- `packages/macro/src/TokenSerialization.cj:198 (TokenSerialization.GetTokensFromNativeBuffer)`

Only the begin triple is serialized. The reconstructed end uses the begin file and row. Multiline and independent endpoints cannot round-trip in this format. The worker format carries both endpoints.

Z3 SAT counterexample `beginRow=1, originalEndRow=2, decodedEndRow=1`.

Recommended fix — Restrict the compact ABI to tokens whose ends are derivable or version it to carry both positions.

## 24. Escape lookup ignores the source file

- `packages/macro/src/MacroEvaluation.cj:70 (isEscapedAt)`
- `packages/basic/src/Position.cj:96 (Position.==)`

If the input stream combines files, an escaped at-sign can inhibit expansion at the same coordinates in another file.

Z3 SAT counterexample `escapedFile=1, otherFile=2, row=1, column=1, matched=True`.

Recommended fix — Compare file identity as well as line and column.

## 25. An unterminated quote can fall through at EOF

- `packages/macro/src/MacroEvaluation.cj:999 (MacroEvaluation.ProcessTokensInQuoteExpr)`
- `packages/macro/src/MacroEvaluation.cj:1018 (MacroEvaluation.ProcessTokensInQuoteExpr)`
- `packages/macro/src/MacroEvaluation.cj:1283 (MacroEvaluation.CreateMacroCallTree)`

The scanner returns Unit with a positive balance when input ends after an opener. The caller continues scanning without a local unmatched-delimiter result. An earlier or later parser may still diagnose the syntax.

Z3 SAT counterexample `tokens=QUOTE LPAREN, cursor=2, balance=1`.

Recommended fix — Return a termination status or document and enforce the balanced-input precondition.

## 26. Rebasing can overflow a representable final line

- `packages/macro/src/MacroProcess.cj:117 (shiftedPosition)`

The intermediate sum exceeds Int64 even when the token offset is zero and the final line is representable.

Z3 SAT counterexample `tokenLine=9223372036854775807, positionLine=9223372036854775807, startLine=1, intermediate=9223372036854775808, final=1`.

Recommended fix — Compute the relative line and column deltas first with checked arithmetic.

## 27. Scope IDs have no exhaustion guard

- `packages/ast/src/ScopeArena.cj:112 (ScopeArena.Append)`
- `packages/ast/src/ScopeArena.cj:113 (ScopeArena.Append)`

The monotone Int64 index advances before narrowing. At this theoretical capacity boundary a checked conversion can fail after consuming an index, or wrapping can alias INVALID.

Z3 SAT counterexample `index=4294967296, nextIndex=4294967297, low32=0`.

Recommended fix — Check capacity before incrementing, as SymbolId.Allocate does.

## 28. An unissued ScopeId can index a missing block

- `packages/ast/src/ScopeArena.cj:95 (ScopeArena.Entry)`
- `packages/ast/src/ScopeArena.cj:178 (ScopeArena.Parent)`

ScopeId is publicly constructible. An invalid raw ID in a new arena reaches a block access without a size check. Smaller unissued IDs may instead hit an empty option.

Z3 SAT counterexample `raw=128, blocks=1, requestedBlock=1`.

Recommended fix — Validate block bounds and publication before returning an entry or limit construction to arena-issued IDs.

## 29. A negative version passes the upper-bound assertion

- `packages/utils/src/PartiallyPersistent.cj:193 (PSet.apply)`
- `packages/utils/src/PartiallyPersistent.cj:195 (PSet.apply)`
- `packages/utils/src/PartiallyPersistent.cj:196 (PSet.apply)`

VersionID is signed. The zero sentinel bypasses indexing, but negative versions reach a negative subscript even if assertions are enabled.

Z3 SAT counterexample `version=-1, stashCount=0, index=-2`.

Recommended fix — Reject negative versions and check both bounds before indexing in every build.

## 30. Self-merge erases the persistent set

- `packages/utils/src/PartiallyPersistent.cj:128 (PSet.merge)`

The snapshot iteration is alias-safe but the unconditional clear also clears the destination when source and destination are identical.

Z3 SAT counterexample `source=1, destination=1, before=1, after=0`.

Recommended fix — Return early for self-merge or enforce distinct operands.

## 31. Applied stash changes bypass the undo log

- `packages/utils/src/PartiallyPersistent.cj:197 (PSet.apply)`
- `packages/utils/src/PartiallyPersistent.cj:228 (PSet.applyOne)`
- `packages/utils/src/PartiallyPersistent.cj:172 (PSet.reset)`

From an empty set insert a key, stash it, apply version 1 and reset. The replay mutates data directly so reset sees an empty log. This differs from an undoable replay contract.

Z3 SAT counterexample `version=1, initialMembership=0, logAfterReplay=0, membershipAfterReset=1`.

Recommended fix — Log replay changes through insert and erase, or explicitly define apply as committing a new baseline.

## 32. Completed task result is single-consumer

- `packages/utils/src/TaskQueue.cj:46 (TaskResult.get)`
- `packages/utils/src/TaskQueue.cj:47 (TaskResult.get)`
- `packages/utils/src/TaskQueue.cj:52 (TaskResult.isCompleted)`

After a successful get the completed flag remains true while the stored value is empty. A second get cannot return the same value. This is a contract boundary if results are intentionally move-only.

Z3 SAT counterexample `calls=2, completed=1, valuePresent=0`.

Recommended fix — Document single consumption and track a consumed state or retain a shareable result.
