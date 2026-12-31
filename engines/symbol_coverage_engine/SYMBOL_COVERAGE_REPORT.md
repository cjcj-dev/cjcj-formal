# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 142 | 4,840 | 3,494 | 73 | 1,273 | 0 | 26.30% | 13,434 | 4,834 |
| cjcj | 24 | 802 | 25,186 | 21,853 | 484 | 2,834 | 15 | 11.31% | 94,380 | 56,704 |
| cangjie-runtime | 49 | 568 | 14,084 | 12,375 | 260 | 1,264 | 185 | 10.29% | 24,186 | 15,560 |
| cangjie-stdx | 48 | 358 | 8,843 | 7,374 | 112 | 1,025 | 332 | 15.35% | 19,520 | 10,784 |
| cjcj-tools | 10 | 241 | 3,340 | 2,640 | 123 | 577 | 0 | 17.28% | 15,072 | 8,089 |
| **合计** | 145 | 2,111 | 56,293 | 47,736 | 1,052 | 6,973 | 532 | 13.33% | 166,592 | 95,971 |

仅统计有函数体的实现时，共 53,345 个，其中 L0 45,008 个、L1 972 个、L2 6,833 个、L3 532 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 197 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。148 个套件有可定位的正向验证与负对照记录。
- **L0** 暂无可唯一归属的引用。仅文件命中、类型名、普通代码片段和无法区分的重载均不加分。
- **L1** 有明确声明锚点或结构、ABI、MC 检查。未通过、超时或缺少对应负对照证据的模型最多计入此级。
- **L2** 声明明确关联到形式模型，回放成功且有相应负对照被拒绝的记录。模型只覆盖选定性质。
- **L3** 有生产代码直连证据。统计 CBMC 验证桩正向运行中 gcov 实测调用的原生函数，以及已编译运行的探针中能定位到特定声明的直接调用。执行命中不代表所有路径已证明。
- 包含仓颉显式声明和 C/C++ 函数定义，按源码统计各平台变体。其中 2,948 个仓颉声明没有函数体，单独标记。保留随库发布的 unittest API，排除测试目录、测试文件、测试夹具、构建产物及测试注解作用域。
- 运行时、编译器和工具按 packages 下的项目分组，两个标准库按声明包分组，原生实现随所属目录归包。文件路径相对仓库根目录。
- 每个 if（含 else if）、match、case、while、for、&&、||、?? 各计一次。原生代码以 switch 和三元问号替代 match 和 ??。局部函数单独计数。决策点用于排序，不能用来推算已执行的分支比例。
- 证据与套件、源码摘要绑定。可在 JSON 的 audit 中查阅模型回放、未消歧的引用和探针命中情况，在各仓 by_file 中查看签名、位置、决策点及证据。

## cjcj-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 29 | `syncLockdepInitFromEnvStr` | `packages/rt_sync/src/sync_lockdep.cj:91:8` |
| 2 | 15 | `ioUringShardTeardownOnThread` | `packages/rt_net/src/iouring_shard.cj:444:8` |
| 3 | 14 | `ioUringRegisterFixedBuffers` | `packages/rt_net/src/iouring_ring.cj:876:8` |
| 4 | 13 | `syncLockdepOnRelease` | `packages/rt_sync/src/sync_lockdep.cj:462:1` |
| 5 | 12 | `ringSetupWithFallback` | `packages/rt_net/src/iouring_ring.cj:372:1` |
| 6 | 12 | `ringProbe` | `packages/rt_net/src/iouring_ring.cj:519:1` |
| 7 | 12 | `ioUringSubmitAndDrain` | `packages/rt_net/src/iouring_ring.cj:1165:8` |
| 8 | 11 | `flushWithSend` | `packages/rt_net/src/iouring_worker.cj:1093:1` |
| 9 | 11 | `zPinRoot` | `packages/rt_zgc_cycle/src/z_mutator.cj:933:1` |
| 10 | 10 | `zWeakWorker` | `packages/rt_zgc_cycle/src/z_mcc_runtime.cj:1499:1` |
| 11 | 9 | `rtApiLoadBarrierPreloaded` | `packages/rt_api/src/rt_entrypoints.cj:407:8` |
| 12 | 9 | `rtApiWriteRefField` | `packages/rt_api/src/rt_entrypoints.cj:503:8` |
| 13 | 9 | `rtSelectMnCoStackKB` | `packages/rt_api/src/rt_mn.cj:172:1` |
| 14 | 9 | `rtSigChainPlan` | `packages/rt_api/src/rt_signal_mutator.cj:188:8` |
| 15 | 9 | `ehStreamUpdateMap` | `packages/rt_eh/src/stack_stream.cj:144:8` |
| 16 | 9 | `dynFindLibForPkgLocked` | `packages/rt_loader/src/dynamic_loader.cj:754:1` |
| 17 | 9 | `omTypeIsOptionLikeRefEnum` | `packages/rt_loader/src/extension_meta.cj:73:8` |
| 18 | 9 | `omTypeIsZeroSizedEnum` | `packages/rt_loader/src/extension_meta.cj:104:8` |
| 19 | 9 | `machoFindCjSectionByKind` | `packages/rt_loader/src/macho_image.cj:403:8` |
| 20 | 9 | `waitLocked` | `packages/rt_net/src/schdfd.cj:646:1` |
| 21 | 9 | `netSockSendtoNonBlock` | `packages/rt_net/src/sock_core.cj:1207:8` |
| 22 | 9 | `updatePollValues` | `packages/rt_sched/handshake.cj:1431:8` |
| 23 | 9 | `CJ_MCC_WasmRegisterExtensionDefs` | `packages/rt_wasm/wasm_typeinfo.cj:559:8` |
| 24 | 9 | `ZColorState.isHeapAddress` | `packages/rt_zgc/src/z_address.cj:533:12` |
| 25 | 9 | `zStoreNativeSlot` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:244:1` |
| 26 | 9 | `zCopyHeapInline` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:649:1` |
| 27 | 9 | `zMccWriteStructField` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:901:8` |
| 28 | 9 | `zCollectionDue` | `packages/rt_zgc_cycle/src/z_mcc_runtime.cj:1967:1` |
| 29 | 9 | `zInstallForwardings` | `packages/rt_zgc_cycle/src/z_relocate.cj:867:1` |
| 30 | 9 | `zRememberedSetLiveCopyAndClear` | `packages/rt_zgc_cycle/src/z_remembered_set.cj:240:8` |
| 31 | 9 | `zRemsetCopyObject` | `packages/rt_zgc_cycle/src/z_remembered_set.cj:440:1` |
| 32 | 9 | `zRemsetMoveObject` | `packages/rt_zgc_cycle/src/z_remembered_set.cj:494:8` |
| 33 | 8 | `apiScratchRelease` | `packages/rt_api/src/rt_base_os.cj:258:1` |
| 34 | 8 | `rtApiParseNumFromEnv` | `packages/rt_api/src/rt_base_os.cj:866:8` |
| 35 | 8 | `rtApiSwsSynchronize` | `packages/rt_api/src/rt_base_os.cj:1440:8` |
| 36 | 8 | `rtApiFlushStoreBarrierBuffer` | `packages/rt_api/src/rt_entrypoints.cj:435:8` |
| 37 | 8 | `rtApiRelocateEdenObject` | `packages/rt_api/src/rt_entrypoints.cj:531:8` |
| 38 | 8 | `rtSigRoute` | `packages/rt_api/src/rt_signal_mutator.cj:86:8` |
| 39 | 8 | `dcName` | `packages/rt_eh/src/demangle_decompress.cj:286:1` |
| 40 | 8 | `dcTupleType` | `packages/rt_eh/src/demangle_decompress.cj:427:1` |
| 41 | 8 | `dmFilter` | `packages/rt_eh/src/demangler.cj:509:1` |
| 42 | 8 | `dmDecl` | `packages/rt_eh/src/demangler.cj:1015:1` |
| 43 | 8 | `extSameRootPackage` | `packages/rt_loader/src/extension_meta.cj:190:8` |
| 44 | 8 | `lookupInSlot` | `packages/rt_loader/src/image_registry.cj:974:1` |
| 45 | 8 | `piFindOrCreateUnit` | `packages/rt_loader/src/package_init.cj:341:1` |
| 46 | 8 | `loaderGetEnumConstructorInfoFromAny` | `packages/rt_loader/src/reflect_runtime.cj:518:8` |
| 47 | 8 | `timRecordTtLocked` | `packages/rt_loader/src/type_info_manager.cj:450:1` |
| 48 | 8 | `xmEnumInfoParsed` | `packages/rt_loader/src/type_info_manager.cj:732:1` |
| 49 | 8 | `timStoreOuter` | `packages/rt_loader/src/type_lookup_cache.cj:171:1` |
| 50 | 8 | `ringEnqueueEx` | `packages/rt_net/src/iouring_ring.cj:603:1` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 119 | `Lexer.CheckUnicodeSecurity` | `packages/lex/src/Lexer.cj:1006:13` |
| 2 | 77 | `DemanglerTypeKind.==` | `packages/mangle/src/Demangler.cj:69:12` |
| 3 | 47 | `GetDiagnoseCategory` | `packages/basic/src/DiagKindRefactor.cj:1079:8` |
| 4 | 40 | `CachedASTFormat_HashedPackage.Verify` | `packages/incremental_compilation/src/CachedASTFormatReadBindings.cj:409:12` |
| 5 | 39 | `ToExprKind` | `packages/chir/src/Enums.cj:735:8` |
| 6 | 35 | `ArenaAST2CHIR.TranslateFunctionBodies` | `packages/chir/src/translate/ArenaAST2CHIR.cj:2108:13` |
| 7 | 35 | `SameMonoType` | `packages/chir/src/translate/ArenaMonoFunctions.cj:13:9` |
| 8 | 32 | `WideCharWidth` | `packages/basic/src/Display.cj:235:9` |
| 9 | 32 | `ArenaCHIRType.TranslateType` | `packages/chir/src/ArenaCHIRType.cj:96:12` |
| 10 | 30 | `ArenaTypeHierarchy.Subtype` | `packages/chir/src/ArenaTypeQueries.cj:655:13` |
| 11 | 30 | `ArenaBuildGlobalConsts` | `packages/chir/src/opt/ArenaRangeAnalysis.cj:451:1` |
| 12 | 30 | `ArenaRulesChecking.Analyze` | `packages/chir/src/opt/ArenaRulesChecking.cj:197:13` |
| 13 | 30 | `ArenaFieldScalarizer.Collect` | `packages/chir/src/opt/ArenaScalarReplacement.cj:309:13` |
| 14 | 30 | `ArenaFieldScalarizer.CollectObjectUse` | `packages/chir/src/opt/ArenaScalarReplacement.cj:781:13` |
| 15 | 30 | `AddOptionBox` | `packages/sema/src/Desugar/AutoBoxing.cj:372:8` |
| 16 | 30 | `CollectValidFuncTys` | `packages/sema/src/TypeCheckCall.cj:4150:10` |
| 17 | 29 | `ArenaRulesChecking.CollectUnused` | `packages/chir/src/opt/ArenaRulesChecking.cj:351:13` |
| 18 | 29 | `CollectExternalReachableRoots` | `packages/chir/src/opt/ArenaSmallOpts.cj:992:8` |
| 19 | 29 | `ArenaWireDecoder.T` | `packages/chir/src/ser/ChirArenaDeserializer.cj:497:5` |
| 20 | 29 | `ArenaAST2CHIR.CheckInlineDependencies` | `packages/chir/src/translate/ArenaAST2CHIR.cj:3672:13` |
| 21 | 29 | `DeCompression.ForwardType` | `packages/mangle/src/DeCompression.cj:481:5` |
| 22 | 29 | `InitializationChecker.CheckInitInFuncBody` | `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:853:13` |
| 23 | 29 | `LowerProperty` | `packages/sema/src/NativeFFI/ArkTS/BeforeBodyTypeCheck/LowerClasses.cj:152:9` |
| 24 | 29 | `InstallClass` | `packages/sema/src/NativeFFI/ArkTS/BeforeTypeCheck/PrepareClasses.cj:114:9` |
| 25 | 29 | `WasmJsSurface.Resolve` | `packages/sema/src/NativeFFI/WasmJS/InteropSurface.cj:136:12` |
| 26 | 29 | `ParseAsmIntegerString` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:357:9` |
| 27 | 29 | `EvalAsmBinary` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:436:9` |
| 28 | 29 | `CanonicalTypeStore.MatchesLive` | `packages/sema/src/TypeManager.cj:703:13` |
| 29 | 28 | `ChirFuncArena.NeedsCompaction` | `packages/chir/src/ChirFuncArena.cj:1663:13` |
| 30 | 28 | `ArenaEscapeGraph.Getter` | `packages/chir/src/opt/ArenaEscapeAnalysis.cj:1197:13` |
| 31 | 28 | `ArenaInlineExpansion.Run` | `packages/chir/src/opt/ArenaFunctionInline.cj:1373:5` |
| 32 | 28 | `ArenaReplaceSrcCodeImportedVal.SelectCodegenImports` | `packages/chir/src/opt/ArenaLatePasses.cj:135:13` |
| 33 | 28 | `ArenaCoverageRun.Run` | `packages/chir/src/opt/ArenaLatePasses.cj:658:5` |
| 34 | 28 | `ArenaConstructorCheck.Collect` | `packages/chir/src/opt/ArenaRulesChecking.cj:1185:13` |
| 35 | 28 | `PackageFormat_CustomTypeDef.Verify` | `packages/chir/src/ser/CHIRFlatBufferBindingsCore.cj:702:5` |
| 36 | 28 | `ArenaAST2CHIR.IsInlineTypeAvailable` | `packages/chir/src/translate/ArenaAST2CHIR.cj:3556:13` |
| 37 | 28 | `Translator.Visit` | `packages/chir/src/translate/TranslatorDecl.cj:256:12` |
| 38 | 28 | `Translator.TranslateNestedFunc` | `packages/chir/src/translate/TranslatorDecl.cj:664:13` |
| 39 | 28 | `ModifiedDecls.Dump` | `packages/incremental_compilation/src/ASTDiff.cj:112:12` |
| 40 | 28 | `Parser.ParseFuncDecl` | `packages/parse/src/ParseDecl.cj:638:5` |
| 41 | 28 | `Signature.init` | `packages/sema/src/NativeFFI/ArkTS/BeforeBodyTypeCheck/LowerFunctions.cj:299:5` |
| 42 | 28 | `GenerateTypeMappingForBaseExpr` | `packages/sema/src/TypeCheckCall.cj:1981:1` |
| 43 | 28 | `TypeChecker.CheckBodyRetType` | `packages/sema/src/TypeCheckExpr/FuncBodyCheck.cj:63:14` |
| 44 | 28 | `TypeChecker.SynthesizeGlobalAsmDecl` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:1319:14` |
| 45 | 28 | `ChkSubscriptExpr` | `packages/sema/src/TypeCheckExpr/SubscriptExpr.cj:11:8` |
| 46 | 27 | `ChirArenaVerification.Run` | `packages/chir/src/ChirArenaVerifier.cj:51:5` |
| 47 | 27 | `LookupHeadlessIntrinsicKind` | `packages/chir/src/IntrinsicKind.cj:496:8` |
| 48 | 27 | `ArenaConstFacts.Identity` | `packages/chir/src/opt/ArenaConstAnalysis.cj:779:13` |
| 49 | 27 | `PruneReferences.Scan` | `packages/chir/src/opt/ArenaPruneUnusedStdInits.cj:271:5` |
| 50 | 27 | `ArenaRulesChecking.UnusedExpression` | `packages/chir/src/opt/ArenaRulesChecking.cj:519:13` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 18 | `CJ_FS_ReadLink` | `stdlib/libs/std/fs/native/file_system_win.c:1655:17` |
| 2 | 18 | `gcd` | `stdlib/libs/std/math/math_funcs.cj:1516:8` |
| 3 | 18 | `gcd` | `stdlib/libs/std/math/math_funcs.cj:1555:8` |
| 4 | 18 | `gcd` | `stdlib/libs/std/math/math_funcs.cj:1594:8` |
| 5 | 18 | `gcd` | `stdlib/libs/std/math/math_funcs.cj:1633:8` |
| 6 | 18 | `SocketCommon.toString` | `stdlib/libs/std/net/socket_impl_common.cj:637:21` |
| 7 | 18 | `sort5Asc` | `stdlib/libs/std/sort/primitive_sort_fast_paths.cj:592:9` |
| 8 | 18 | `sort5Desc` | `stdlib/libs/std/sort/primitive_sort_fast_paths.cj:675:9` |
| 9 | 18 | `FailureReport.renderDeclarationNameAndKind` | `stdlib/libs/std/unittest/mock/failure_report.cj:109:5` |
| 10 | 17 | `EnumDecl.toTokens` | `stdlib/libs/std/ast/decls.cj:626:12` |
| 11 | 17 | `FuncDecl.toTokens` | `stdlib/libs/std/ast/decls.cj:949:12` |
| 12 | 17 | `ASTMode.==` | `stdlib/libs/std/ast/modal.cj:27:12` |
| 13 | 17 | `createPropDecl` | `stdlib/libs/std/ast/parse_decl.cj:678:1` |
| 14 | 17 | `createRefType` | `stdlib/libs/std/ast/parse_type.cj:108:1` |
| 15 | 17 | `StringLazySplitIterator.initPureSubstrMatchesLocal` | `stdlib/libs/std/core/string_common.cj:741:13` |
| 16 | 17 | `tryRadixSortFloat64` | `stdlib/libs/std/sort/primitive_sort_fast_paths.cj:1900:9` |
| 17 | 17 | `tryRadixSortFloat32` | `stdlib/libs/std/sort/primitive_sort_fast_paths.cj:1994:9` |
| 18 | 17 | `Array.mergeFromLeft` | `stdlib/libs/std/sort/stable_sort.cj:502:13` |
| 19 | 17 | `Array.mergeFromRight` | `stdlib/libs/std/sort/stable_sort.cj:611:13` |
| 20 | 17 | `Color.==` | `stdlib/libs/std/unittest/common/pretty.cj:25:12` |
| 21 | 17 | `shieldEscapeSeq` | `stdlib/libs/std/unittest/common/util.cj:49:11` |
| 22 | 17 | `OneLineDiffBuilder.computeDiff` | `stdlib/libs/std/unittest/diff/one_line_diff.cj:61:20` |
| 23 | 17 | `TestProgressCollector.updateBody` | `stdlib/libs/std/unittest/reporter_progress_tests.cj:417:13` |
| 24 | 16 | `checkStringBody` | `stdlib/libs/std/ast/common.cj:357:1` |
| 25 | 16 | `createQualifiedType` | `stdlib/libs/std/ast/parse_type.cj:149:1` |
| 26 | 16 | `HashSet.probeLocal` | `stdlib/libs/std/collection/hash_set.cj:1015:13` |
| 27 | 16 | `String.split` | `stdlib/libs/std/core/string.cj:1093:20` |
| 28 | 16 | `String.replace` | `stdlib/libs/std/core/string.cj:1314:20` |
| 29 | 16 | `readTcp` | `stdlib/libs/std/net/native/net_wasip3.c:479:12` |
| 30 | 16 | `buildSubProcess` | `stdlib/libs/std/process/process.cj:630:1` |
| 31 | 16 | `ZoneRule.parse` | `stdlib/libs/std/time/timezone.cj:58:5` |
| 32 | 16 | `parseTZOffset` | `stdlib/libs/std/time/timezone.cj:706:1` |
| 33 | 16 | `handleEscape` | `stdlib/libs/std/unittest/common/json_native.cj:620:1` |
| 34 | 16 | `PrettyPrinter.printEditScript` | `stdlib/libs/std/unittest/diff/multiline_diff.cj:281:13` |
| 35 | 16 | `PackageTextReport.printEntry` | `stdlib/libs/std/unittest/text_report.cj:303:13` |
| 36 | 15 | `checkMultilineBodyRunes` | `stdlib/libs/std/ast/common.cj:435:1` |
| 37 | 15 | `generateRefExpr` | `stdlib/libs/std/ast/parse_expr.cj:238:1` |
| 38 | 15 | `createConstructorWithAt` | `stdlib/libs/std/ast/parse_node.cj:801:1` |
| 39 | 15 | `createVArrayType` | `stdlib/libs/std/ast/parse_type.cj:277:1` |
| 40 | 15 | `HashMap.get` | `stdlib/libs/std/collection/hash_map.cj:1305:20` |
| 41 | 15 | `HashMap.get` | `stdlib/libs/std/collection/hash_map.cj:1377:20` |
| 42 | 15 | `HashMap.replace` | `stdlib/libs/std/collection/hash_map.cj:2877:20` |
| 43 | 15 | `HashMap.remove` | `stdlib/libs/std/collection/hash_map.cj:3164:20` |
| 44 | 15 | `HashMap.contains` | `stdlib/libs/std/collection/hash_map.cj:3614:12` |
| 45 | 15 | `String.toAsciiLower` | `stdlib/libs/std/core/string.cj:1591:12` |
| 46 | 15 | `String.toAsciiUpper` | `stdlib/libs/std/core/string.cj:1691:12` |
| 47 | 15 | `scanByteInRange` | `stdlib/libs/std/core/string.cj:3790:1` |
| 48 | 15 | `indexOfSubstrLocal` | `stdlib/libs/std/core/string.cj:4330:1` |
| 49 | 15 | `StringBuilder.append` | `stdlib/libs/std/core/string_builder.cj:413:12` |
| 50 | 15 | `InitEnvironment` | `stdlib/libs/std/env/native/env_wasm.c:43:16` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 45 | `CJ_JSON_TapeScan` | `src/stdx/encoding/json/native/json_tape.c:387:9` |
| 2 | 32 | `ScanNumber` | `src/stdx/encoding/json/native/json_tape.c:219:16` |
| 3 | 27 | `Type.checkSubType` | `src/stdx/chir/type.cj:548:13` |
| 4 | 19 | `FlatbufferNodeTranslator.getPrimitiveTypeKind` | `src/stdx/syntax/parser_impl.cj:749:13` |
| 5 | 19 | `SyntaxNodeImplTranslator.transAssignOpKind` | `src/stdx/syntax/syntax_node_impl_translator.cj:2189:13` |
| 6 | 18 | `MacroError.toString` | `src/stdx/actors/macros/macro_errors.cj:39:21` |
| 7 | 18 | `gateBlock` | `src/stdx/contract/macros/validation/type.cj:836:1` |
| 8 | 18 | `BufferedReader.scanBufferedHead` | `src/stdx/net/http/buffered_conn.cj:830:13` |
| 9 | 18 | `ClientStream.writeHeaders` | `src/stdx/net/http/stream_client.cj:561:13` |
| 10 | 18 | `Http2ClientEngineConn.readBody` | `src/stdx/net/http/stream_client.cj:1275:5` |
| 11 | 18 | `FlatbufferNodeTranslator.transFuncBody` | `src/stdx/syntax/parser_impl.cj:2800:5` |
| 12 | 18 | `FlatbufferNodeTranslator.transLitConst` | `src/stdx/syntax/parser_impl.cj:4730:13` |
| 13 | 18 | `SyntaxNodeImplTranslator.transStringLitConstExpr` | `src/stdx/syntax/syntax_node_impl_translator.cj:1938:13` |
| 14 | 17 | `CHIRDeserializerImpl.getValue` | `src/stdx/chir/deserialize.cj:696:13` |
| 15 | 17 | `Tar.extract` | `src/stdx/compress/tar/tar.cj:105:19` |
| 16 | 17 | `injectCtorInvariantsInTry` | `src/stdx/contract/macros/generate/constructor.cj:855:1` |
| 17 | 17 | `validateGhostToken` | `src/stdx/contract/macros/validation/type.cj:365:1` |
| 18 | 17 | `parseHeader` | `src/stdx/crypto/common/pem_parser.cj:132:1` |
| 19 | 17 | `handleEscape` | `src/stdx/encoding/json/native.cj:813:1` |
| 20 | 17 | `Form.init` | `src/stdx/encoding/url/form.cj:56:12` |
| 21 | 17 | `HttpClient1.request` | `src/stdx/net/http/http_client1_1.cj:56:12` |
| 22 | 17 | `HttpHeaders.writeTo` | `src/stdx/net/http/http_header.cj:466:5` |
| 23 | 17 | `HttpEngineConn1.checkResponseHeader` | `src/stdx/net/http/http_server1_1.cj:1289:5` |
| 24 | 17 | `HttpEngineConn1.writeResponse` | `src/stdx/net/http/http_server1_1.cj:1363:12` |
| 25 | 17 | `KeylessAcDecryptInit` | `src/stdx/net/tls/native/provider_asymcipher.c:300:12` |
| 26 | 17 | `FlatbufferNodeTranslator.transDecl` | `src/stdx/syntax/parser_impl.cj:1302:13` |
| 27 | 17 | `SyntaxNodeImplTranslator.transFuncDecl` | `src/stdx/syntax/syntax_node_impl_translator.cj:1132:13` |
| 28 | 16 | `SM4.encrypt` | `src/stdx/crypto/crypto/sm4.cj:507:12` |
| 29 | 16 | `parseJsonRawString` | `src/stdx/encoding/json/native.cj:725:1` |
| 30 | 16 | `handleEscape` | `src/stdx/encoding/json/native.cj:1373:9` |
| 31 | 16 | `innerParseIPv6` | `src/stdx/encoding/url/url_util.cj:622:1` |
| 32 | 16 | `Client.checkReq` | `src/stdx/net/http/client.cj:571:13` |
| 33 | 16 | `H2Error.fromCode` | `src/stdx/net/http/utils2_0.cj:197:12` |
| 34 | 16 | `ContextKey.configure` | `src/stdx/net/tls/context_cache.cj:83:5` |
| 35 | 16 | `KeylessMatch` | `src/stdx/net/tls/native/provider_keymgt.c:327:12` |
| 36 | 16 | `KeylessGetRsaParams` | `src/stdx/net/tls/native/provider_keymgt.c:401:12` |
| 37 | 16 | `EncodePss` | `src/stdx/net/tls/native/provider_signature.c:330:12` |
| 38 | 16 | `SignatureSchemeType.==` | `src/stdx/net/tls/tls_signature.cj:93:12` |
| 39 | 16 | `AssignExpr.getAssignOpPos` | `src/stdx/syntax/expr.cj:299:12` |
| 40 | 16 | `SeeingPrimitiveTypeAndDot` | `src/stdx/syntax/native/ParserSyntaxImpl.h:101:10` |
| 41 | 16 | `SyntaxNodeImplCreator.createModifierImpl` | `src/stdx/syntax/syntax_node_impl_creator.cj:341:12` |
| 42 | 16 | `SyntaxNodeImplCreator.createAssignExprImpl` | `src/stdx/syntax/syntax_node_impl_creator.cj:1250:12` |
| 43 | 16 | `SyntaxNodeImplTranslator.transModifier` | `src/stdx/syntax/syntax_node_impl_translator.cj:545:13` |
| 44 | 15 | `functionToString` | `src/stdx/chir/to_string_utils.cj:107:10` |
| 45 | 15 | `IntType.getByKind` | `src/stdx/chir/type.cj:1445:20` |
| 46 | 15 | `TarHeader.addPaxData` | `src/stdx/compress/tar/tar_header.cj:74:5` |
| 47 | 15 | `compoundOperator` | `src/stdx/contract/macros/generate/auxiliary.cj:447:1` |
| 48 | 15 | `markAssignmentsInRange` | `src/stdx/contract/macros/validation/type.cj:526:1` |
| 49 | 15 | `CJ_OpenSSL_SetPath` | `src/stdx/dynamicLoader/opensslSymbols.c:187:5` |
| 50 | 15 | `JsonReader.skip` | `src/stdx/encoding/json/stream/json_reader.cj:308:12` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 129 | `scanDeclarations` | `packages/cjpm/src/implement/map.cj:456:9` |
| 2 | 23 | `CompletionRequest.result` | `packages/lsp/server/src/Completion.cj:150:5` |
| 3 | 22 | `constructSourceLocations` | `packages/cjpm/src/config/cjmp.cj:1117:9` |
| 4 | 22 | `verifyNativeExeAndDynamicCheckContentsAndCorruptionRebuild` | `packages/cjpm/src/implement/build_parallel.cj:2309:1` |
| 5 | 22 | `Parser.value` | `packages/cjpm/src/toml/parser.cj:214:5` |
| 6 | 22 | `Parser.addContext` | `packages/cjpm/src/toml/parser.cj:481:5` |
| 7 | 22 | `HttpView.buildTypes` | `packages/cjprof/src/http.cj:108:5` |
| 8 | 22 | `SemanticDocument.Hover` | `packages/lsp/src/Semantics.cj:701:12` |
| 9 | 21 | `TestAnnotationScanner.scan` | `packages/cjcov/src/core/parsecov.cj:353:5` |
| 10 | 21 | `RegexPayloadCheck.text` | `packages/cjlint/src/RegexRules.cj:42:5` |
| 11 | 21 | `JNI_OnLoad` | `packages/cjprof/native/jni-bootstrap.c:15:24` |
| 12 | 21 | `SnapshotStore.rootDiff` | `packages/cjprof/src/snapshot.cj:235:5` |
| 13 | 21 | `MessageFramer.findResyncHeaderStart` | `packages/lsp/protocol/src/Framing.cj:42:13` |
| 14 | 21 | `CompletionIndex.collect` | `packages/lsp/src/Completion.cj:108:5` |
| 15 | 21 | `SemanticDocument.CheckCompletion` | `packages/lsp/src/Semantics.cj:648:12` |
| 16 | 20 | `JsonReader.stringValue` | `packages/cjlint/src/Json.cj:80:5` |
| 17 | 20 | `TestQualityAnalyzer.collectDecl` | `packages/cjlint/src/TestQualityRules.cj:303:13` |
| 18 | 20 | `appendCommandOptions` | `packages/cjpm/src/implement/build.cj:1095:1` |
| 19 | 20 | `Analysis.calculateRetained` | `packages/cjprof/src/analysis.cj:101:5` |
| 20 | 20 | `ProfileCache.save` | `packages/cjprof/src/cache.cj:48:12` |
| 21 | 19 | `NormalizedType` | `packages/cjcompat/src/Comparison.cj:9:1` |
| 22 | 19 | `SameExpr` | `packages/cjcompat/src/VariableRules.cj:23:9` |
| 23 | 19 | `serializationCall` | `packages/cjlint/src/SerializationRules.cj:62:1` |
| 24 | 19 | `ShadowCheck.leave` | `packages/cjlint/src/ShadowRules.cj:138:5` |
| 25 | 19 | `MetaData.deserialize` | `packages/cjpm/src/config/meta_data.cj:288:19` |
| 26 | 19 | `TomlInfo.replaceJsonEnvVars` | `packages/cjpm/src/config/toml.cj:179:12` |
| 27 | 19 | `record` | `packages/cjprof/src/record.cj:223:1` |
| 28 | 19 | `main` | `packages/cjtrace-recover/src/cjtrace-recover.cj:325:1` |
| 29 | 19 | `locateDefaultTag` | `packages/hle/src/tool/common.cj:423:9` |
| 30 | 19 | `CompletionRequest.syntaxItems` | `packages/lsp/server/src/Completion.cj:202:13` |
| 31 | 19 | `SemanticDocument.macroHover` | `packages/lsp/src/Semantics.cj:467:13` |
| 32 | 18 | `responsibilityLines` | `packages/cjlint/src/FunctionRules.cj:56:1` |
| 33 | 18 | `SerializationFlowCheck.collect` | `packages/cjlint/src/SerializationFlowRules.cj:84:5` |
| 34 | 18 | `SpawnMutexCheck.run` | `packages/cjlint/src/SpawnMutexRules.cj:217:5` |
| 35 | 18 | `FlowFunctionSpec.matches` | `packages/cjlint/src/TaintRules.cj:55:5` |
| 36 | 18 | `fileOperation` | `packages/cjlint/src/TemporaryFileRules.cj:6:1` |
| 37 | 18 | `checkResolvedBinary` | `packages/cjlint/src/TypeRules.cj:53:1` |
| 38 | 18 | `RequiresPackages.deserialize` | `packages/cjpm/src/config/cjc_dependency.cj:100:19` |
| 39 | 18 | `CJMPError.toString` | `packages/cjpm/src/config/cjmp.cj:1241:12` |
| 40 | 18 | `parseEachArgs` | `packages/cjpm/src/config/common_util.cj:261:1` |
| 41 | 18 | `TargetConfig.deserialize` | `packages/cjpm/src/config/target.cj:177:19` |
| 42 | 18 | `TomlInfo.deserialize` | `packages/cjpm/src/config/toml.cj:86:19` |
| 43 | 18 | `fileUri` | `packages/lsp/server/src/main.cj:101:1` |
| 44 | 18 | `SemanticDocument.renameAllowed` | `packages/lsp/src/Semantics.cj:610:13` |
| 45 | 17 | `restrictedNodeKeyword` | `packages/cjlint/src/RestrictedSyntaxRules.cj:42:1` |
| 46 | 17 | `shadowMembers` | `packages/cjlint/src/ShadowRules.cj:22:1` |
| 47 | 17 | `matchOption` | `packages/cjpm/src/command/common.cj:79:1` |
| 48 | 17 | `deserializeResolve` | `packages/cjpm/src/config/history.cj:218:1` |
| 49 | 17 | `Parser.replaceEscapes` | `packages/cjpm/src/toml/parser.cj:664:5` |
| 50 | 17 | `retainedSemanticOption` | `packages/lsp/server/src/Project.cj:9:9` |
