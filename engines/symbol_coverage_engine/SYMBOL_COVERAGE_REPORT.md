# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 138 | 4,714 | 3,438 | 110 | 1,166 | 0 | 24.73% | 12,968 | 5,048 |
| cjcj | 24 | 797 | 25,054 | 21,782 | 546 | 2,704 | 22 | 10.88% | 93,809 | 57,904 |
| cangjie-runtime | 49 | 568 | 14,057 | 12,351 | 260 | 1,261 | 185 | 10.29% | 24,059 | 15,486 |
| cangjie-stdx | 48 | 355 | 8,753 | 7,286 | 112 | 1,023 | 332 | 15.48% | 19,157 | 10,450 |
| cjcj-tools | 10 | 238 | 3,315 | 2,620 | 125 | 570 | 0 | 17.19% | 14,979 | 7,900 |
| **合计** | 145 | 2,096 | 55,893 | 47,477 | 1,153 | 6,724 | 539 | 12.99% | 164,972 | 96,788 |

仅统计有函数体的实现时，共 52,965 个，其中 L0 44,768 个、L1 1,060 个、L2 6,598 个、L3 539 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 194 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。140 个套件有可定位的正向验证与负对照记录。
- **L0** 暂无可唯一归属的引用。仅文件命中、类型名、普通代码片段和无法区分的重载均不加分。
- **L1** 有明确声明锚点或结构、ABI、MC 检查。未通过、超时或缺少对应负对照证据的模型最多计入此级。
- **L2** 声明明确关联到形式模型，回放成功且有相应负对照被拒绝的记录。模型只覆盖选定性质。
- **L3** 有生产代码直连证据。统计 CBMC 验证桩正向运行中 gcov 实测调用的原生函数，以及已编译运行的探针中能定位到特定声明的直接调用。执行命中不代表所有路径已证明。
- 包含仓颉显式声明和 C/C++ 函数定义，按源码统计各平台变体。其中 2,928 个仓颉声明没有函数体，单独标记。保留随库发布的 unittest API，排除测试目录、测试文件、测试夹具、构建产物及测试注解作用域。
- 运行时、编译器和工具按 packages 下的项目分组，两个标准库按声明包分组，原生实现随所属目录归包。文件路径相对仓库根目录。
- 每个 if（含 else if）、match、case、while、for、&&、||、?? 各计一次。原生代码以 switch 和三元问号替代 match 和 ??。局部函数单独计数。决策点用于排序，不能用来推算已执行的分支比例。
- 证据与套件、源码摘要绑定。可在 JSON 的 audit 中查阅模型回放、未消歧的引用和探针命中情况，在各仓 by_file 中查看签名、位置、决策点及证据。

## 回放限制

以下 4 个套件的完整回放未成功，原因包括锚点变化、超时或缺少 CBMC。其回放不计入 L2。单独编译并成功运行的正向探针仍可提供 L3 证据。

`cbmc/stdlib_native_c`、`cbmc/stdx_crypto_compress_c`、`cbmc/stdx_tls_ciphers_bio_c`、`cbmc/stdx_tls_impl_c`

## cjcj-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 11 | `dmIsQualified` | `packages/rt_eh/src/demangler.cj:254:1` |
| 2 | 11 | `ehStubFrameType` | `packages/rt_eh/src/frame_unwind.cj:447:1` |
| 3 | 11 | `loaderRunPendingInitializers` | `packages/rt_loader/src/dynamic_loader.cj:471:8` |
| 4 | 11 | `loaderRegisterLibrarySymbol` | `packages/rt_loader/src/dynamic_loader.cj:849:8` |
| 5 | 11 | `loaderBoxFieldValue` | `packages/rt_loader/src/reflect_runtime.cj:247:1` |
| 6 | 11 | `tiRangesBuild` | `packages/rt_loader/src/type_info_fast_map.cj:188:8` |
| 7 | 11 | `timResolveGenericTypeFromArgs` | `packages/rt_loader/src/type_info_manager.cj:1509:1` |
| 8 | 11 | `TimBoundList.add` | `packages/rt_loader/src/type_info_manager.cj:2400:9` |
| 9 | 11 | `rawMemZero` | `packages/rt_mem/src/raw_ptr.cj:327:8` |
| 10 | 11 | `rawMemCopy` | `packages/rt_mem/src/raw_ptr.cj:346:8` |
| 11 | 11 | `ioUringRegisterBufRing` | `packages/rt_net/src/iouring_ring.cj:570:8` |
| 12 | 11 | `workerRing` | `packages/rt_net/src/iouring_worker.cj:170:1` |
| 13 | 11 | `flushWithSend` | `packages/rt_net/src/iouring_worker.cj:1059:1` |
| 14 | 11 | `netSockRecvfromNonBlock` | `packages/rt_net/src/sock_core.cj:1320:8` |
| 15 | 11 | `schedPlatformHook` | `packages/rt_sched/sched_live.cj:198:1` |
| 16 | 11 | `inject` | `packages/rt_sched/sched_live.cj:2579:1` |
| 17 | 11 | `schedCaptureStackPcs` | `packages/rt_sched/sched_live.cj:6650:1` |
| 18 | 11 | `schedCollectStoppedSnapshots` | `packages/rt_sched/standalone.cj:255:8` |
| 19 | 11 | `__truncsfhf2` | `packages/rt_wasm/wasm_eh_reactor_jspi.cj:1657:8` |
| 20 | 11 | `findExtData` | `packages/rt_wasm/wasm_typeinfo.cj:747:1` |
| 21 | 11 | `p3WaitWordThunk` | `packages/rt_wasm/wasm_wasip3.cj:538:1` |
| 22 | 11 | `zRunJob` | `packages/rt_zgc_cycle/src/z_driver.cj:173:1` |
| 23 | 11 | `zFollowArray` | `packages/rt_zgc_cycle/src/z_driver.cj:573:1` |
| 24 | 11 | `zMccWriteGeneric` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:943:8` |
| 25 | 11 | `zMccReadGeneric` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:973:8` |
| 26 | 11 | `zPinRoot` | `packages/rt_zgc_cycle/src/z_mutator.cj:933:1` |
| 27 | 10 | `apiScratchAcquire` | `packages/rt_api/src/rt_base_os.cj:212:1` |
| 28 | 10 | `rtApiIsPosNumber` | `packages/rt_api/src/rt_base_os.cj:761:8` |
| 29 | 10 | `rtApiFormatPrettyU64` | `packages/rt_api/src/rt_base_os.cj:1281:8` |
| 30 | 10 | `dmPackageName` | `packages/rt_eh/src/demangler.cj:412:1` |
| 31 | 10 | `dmParamTypes` | `packages/rt_eh/src/demangler.cj:621:1` |
| 32 | 10 | `ehDescribeLiteFrames` | `packages/rt_eh/src/stack_stream.cj:419:8` |
| 33 | 10 | `edTargetMatchesTi` | `packages/rt_loader/src/type_info_manager.cj:1652:1` |
| 34 | 10 | `ringEnvMode` | `packages/rt_net/src/iouring_ring.cj:360:1` |
| 35 | 10 | `ioUringDrainCqes` | `packages/rt_net/src/iouring_ring.cj:672:8` |
| 36 | 10 | `takeStream` | `packages/rt_net/src/iouring_worker.cj:566:1` |
| 37 | 10 | `noteReadMiss` | `packages/rt_net/src/iouring_worker.cj:639:1` |
| 38 | 10 | `netDarwinSockAddrFromLinux` | `packages/rt_net/src/net_pal_darwin.cj:182:8` |
| 39 | 10 | `netPalPoll` | `packages/rt_net/src/net_pal_darwin.cj:545:1` |
| 40 | 10 | `sendNonBlockPinned` | `packages/rt_net/src/sock_core.cj:834:1` |
| 41 | 10 | `ownedProcessor` | `packages/rt_sched/sched_live.cj:1610:1` |
| 42 | 10 | `schedLiveScheduleStart` | `packages/rt_sched/sched_live.cj:4129:8` |
| 43 | 10 | `scheduleStopMode` | `packages/rt_sched/sched_live.cj:4275:1` |
| 44 | 10 | `schedLiveVerifyThreadLocalDataLayout` | `packages/rt_sched/sched_live.cj:6068:8` |
| 45 | 10 | `darwinEpollPwaitCompat` | `packages/rt_sys/src/platform_darwin.cj:1649:1` |
| 46 | 10 | `checkHeaderAndIsLeaf` | `packages/rt_wasm/wasm_gc.cj:136:1` |
| 47 | 10 | `buildInstName` | `packages/rt_wasm/wasm_typeinfo.cj:297:1` |
| 48 | 10 | `cjw_init_static_generic_tis` | `packages/rt_wasm/wasm_typeinfo.cj:599:8` |
| 49 | 10 | `ZColorState.isValidPointer` | `packages/rt_zgc/src/z_address.cj:761:12` |
| 50 | 10 | `zTryCopyRef` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:542:1` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 119 | `Lexer.CheckUnicodeSecurity` | `packages/lex/src/Lexer.cj:1006:13` |
| 2 | 77 | `DemanglerTypeKind.==` | `packages/mangle/src/Demangler.cj:69:12` |
| 3 | 47 | `GetDiagnoseCategory` | `packages/basic/src/DiagKindRefactor.cj:1079:8` |
| 4 | 39 | `ToExprKind` | `packages/chir/src/Enums.cj:735:8` |
| 5 | 38 | `ArenaRulesChecking.RunOnPackage` | `packages/chir/src/opt/ArenaRulesChecking.cj:123:12` |
| 6 | 38 | `CachedASTFormat_HashedPackage.Verify` | `packages/incremental_compilation/src/CachedASTFormatReadBindings.cj:407:12` |
| 7 | 38 | `DiagnoseArkTSDeclarations` | `packages/sema/src/NativeFFI/ArkTS/BeforeTypeCheck/DiagnoseDeclarations.cj:96:8` |
| 8 | 37 | `ArenaClosureConversionPass.ConvertGlobalUsesAndScanLambdas` | `packages/chir/src/opt/ArenaClosureConversion.cj:2234:13` |
| 9 | 37 | `ArenaRulesChecking.UnusedDebug` | `packages/chir/src/opt/ArenaRulesChecking.cj:468:13` |
| 10 | 37 | `InstantiationPolicy.computeRequireInstantiation` | `packages/sema/src/GenericInstantiation/InstantiationPolicy.cj:86:13` |
| 11 | 37 | `LocalTypeArgumentSynthesis.SynthesizeGroup` | `packages/sema/src/LocalTypeArgumentSynthesis.cj:374:13` |
| 12 | 37 | `TypeChecker.InferMemberAccess` | `packages/sema/src/TypeCheckExpr/MemberAccess.cj:690:14` |
| 13 | 36 | `ArenaReplaceSrcCodeImportedVal.Run` | `packages/chir/src/opt/ArenaLatePasses.cj:18:12` |
| 14 | 36 | `FillTypeArgumentsTy` | `packages/sema/src/TypeCheckCall.cj:3144:9` |
| 15 | 36 | `PostTypeCheckInvariantCollector.checkClassLikeMembers` | `packages/sema/src/TypeCheckExpr/PostTypeCheckInvariants.cj:232:13` |
| 16 | 35 | `ArenaAST2CHIR.TranslateFunctionBodies` | `packages/chir/src/translate/ArenaAST2CHIR.cj:2108:13` |
| 17 | 35 | `SameMonoType` | `packages/chir/src/translate/ArenaMonoFunctions.cj:13:9` |
| 18 | 35 | `BindArkTSSupportReferences` | `packages/sema/src/NativeFFI/ArkTS/BeforeBodyTypeCheck/LowerFunctions.cj:61:8` |
| 19 | 35 | `SynBinaryExpr` | `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1409:8` |
| 20 | 35 | `FilterAndCheckTargetsOfNameAccess` | `packages/sema/src/TypeCheckReference.cj:926:8` |
| 21 | 34 | `ArenaNoSideEffectMarker.Matches` | `packages/chir/src/opt/ArenaCanonPasses.cj:364:13` |
| 22 | 34 | `ArenaClosureConversionPass.InlineThrowingForm` | `packages/chir/src/opt/ArenaClosureConversion.cj:1262:13` |
| 23 | 34 | `ArenaCoverageRun.TraceMemoryComparison` | `packages/chir/src/opt/ArenaLatePasses.cj:873:13` |
| 24 | 34 | `ArenaFieldScalarizer.CompositeSlotWidth` | `packages/chir/src/opt/ArenaScalarReplacement.cj:617:13` |
| 25 | 34 | `WireBodyDecoder.Payload` | `packages/chir/src/ser/ChirArenaDeserializer.cj:1130:13` |
| 26 | 34 | `ArenaMonoFunctions.ConcreteBindings` | `packages/chir/src/translate/ArenaMonoFunctions.cj:188:5` |
| 27 | 34 | `MemberShapeError` | `packages/sema/src/NativeFFI/ArkTS/BeforeTypeCheck/PrepareClasses.cj:40:1` |
| 28 | 33 | `ChirArenaPackage.ReleaseWireMetadataForCodeGen` | `packages/chir/src/ChirArenaPackage.cj:264:12` |
| 29 | 33 | `TypeKindName` | `packages/chir/src/Enums.cj:98:8` |
| 30 | 33 | `ArenaClosureConversionPass.ConvertDeclarations` | `packages/chir/src/opt/ArenaClosureConversion.cj:2687:13` |
| 31 | 33 | `ArenaReplaceSrcCodeImportedVal.CanKeepCodegenBody` | `packages/chir/src/opt/ArenaLatePasses.cj:175:13` |
| 32 | 33 | `ArenaRulesChecking.DeadExpression` | `packages/chir/src/opt/ArenaRulesChecking.cj:805:13` |
| 33 | 33 | `ArenaFieldScalarizer.CollectAddress` | `packages/chir/src/opt/ArenaScalarReplacement.cj:827:13` |
| 34 | 33 | `ArkTSDeclOptionsDiagnose` | `packages/sema/src/NativeFFI/ArkTS/Utils/FunctionSource.cj:1636:8` |
| 35 | 33 | `IsGenericCall` | `packages/sema/src/TypeCheckCall.cj:4364:9` |
| 36 | 32 | `WideCharWidth` | `packages/basic/src/Display.cj:235:9` |
| 37 | 32 | `ArenaCHIRType.TranslateType` | `packages/chir/src/ArenaCHIRType.cj:96:12` |
| 38 | 32 | `IsExternalFunctionRoot` | `packages/chir/src/opt/ArenaSmallOpts.cj:1069:9` |
| 39 | 32 | `ArenaDeadRegion.Sweep` | `packages/chir/src/opt/ArenaSmallOpts.cj:1141:5` |
| 40 | 32 | `ExtendBoxMarker.MarkBoxPointHandleArrayExpr` | `packages/sema/src/ExtendBoxMarker.cj:268:13` |
| 41 | 32 | `MonoCollector.QueueWalk` | `packages/sema/src/GenericInstantiation/MonoCollector.cj:446:13` |
| 42 | 32 | `preCheckCollectDeclMapAndCheckRedefinitionForOneSymbol` | `packages/sema/src/PreCheck.cj:309:9` |
| 43 | 32 | `FilterTypeMappings` | `packages/sema/src/TypeCheckCall.cj:4077:9` |
| 44 | 32 | `TypeChecker.CheckVarWithPatternDecl` | `packages/sema/src/TypeCheckExpr/DeclCheck.cj:847:13` |
| 45 | 32 | `ContainsManagedRef` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:151:9` |
| 46 | 32 | `TypeChecker.TryInferFromSyntaxInfo` | `packages/sema/src/TypeCheckExpr/LambdaExpr.cj:342:13` |
| 47 | 32 | `TypeManager.CopyIdealComposite` | `packages/sema/src/TypeManager.cj:2597:13` |
| 48 | 31 | `ArenaTypeHierarchy.Subtype` | `packages/chir/src/ArenaTypeQueries.cj:655:13` |
| 49 | 31 | `ArenaClosureConversionPass.ReconcileABI` | `packages/chir/src/opt/ArenaClosureConversion.cj:3677:13` |
| 50 | 31 | `ArenaConstAnalysis.init` | `packages/chir/src/opt/ArenaConstAnalysis.cj:243:12` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 18 | `CJ_FS_ReadLink` | `stdlib/libs/std/fs/native/file_system_win.c:1621:17` |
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
| 15 | 17 | `StringLazySplitIterator.initPureSubstrMatchesLocal` | `stdlib/libs/std/core/string_common.cj:749:13` |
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
| 26 | 16 | `String.split` | `stdlib/libs/std/core/string.cj:1167:20` |
| 27 | 16 | `String.replace` | `stdlib/libs/std/core/string.cj:1388:20` |
| 28 | 16 | `readTcp` | `stdlib/libs/std/net/native/net_wasip3.c:479:12` |
| 29 | 16 | `buildSubProcess` | `stdlib/libs/std/process/process.cj:630:1` |
| 30 | 16 | `ZoneRule.parse` | `stdlib/libs/std/time/timezone.cj:58:5` |
| 31 | 16 | `parseTZOffset` | `stdlib/libs/std/time/timezone.cj:706:1` |
| 32 | 16 | `handleEscape` | `stdlib/libs/std/unittest/common/json_native.cj:620:1` |
| 33 | 16 | `PrettyPrinter.printEditScript` | `stdlib/libs/std/unittest/diff/multiline_diff.cj:281:13` |
| 34 | 16 | `PackageTextReport.printEntry` | `stdlib/libs/std/unittest/text_report.cj:303:13` |
| 35 | 15 | `checkMultilineBodyRunes` | `stdlib/libs/std/ast/common.cj:435:1` |
| 36 | 15 | `generateRefExpr` | `stdlib/libs/std/ast/parse_expr.cj:238:1` |
| 37 | 15 | `createConstructorWithAt` | `stdlib/libs/std/ast/parse_node.cj:803:1` |
| 38 | 15 | `createVArrayType` | `stdlib/libs/std/ast/parse_type.cj:277:1` |
| 39 | 15 | `HashMap.get` | `stdlib/libs/std/collection/hash_map.cj:1305:20` |
| 40 | 15 | `HashMap.get` | `stdlib/libs/std/collection/hash_map.cj:1377:20` |
| 41 | 15 | `HashMap.replace` | `stdlib/libs/std/collection/hash_map.cj:2877:20` |
| 42 | 15 | `HashMap.remove` | `stdlib/libs/std/collection/hash_map.cj:3164:20` |
| 43 | 15 | `HashMap.contains` | `stdlib/libs/std/collection/hash_map.cj:3614:12` |
| 44 | 15 | `String.toAsciiLower` | `stdlib/libs/std/core/string.cj:1665:12` |
| 45 | 15 | `String.toAsciiUpper` | `stdlib/libs/std/core/string.cj:1765:12` |
| 46 | 15 | `StringBuilder.append` | `stdlib/libs/std/core/string_builder.cj:396:12` |
| 47 | 15 | `checkInvalid` | `stdlib/libs/std/core/string_common.cj:276:1` |
| 48 | 15 | `checkInvalid` | `stdlib/libs/std/core/string_common.cj:310:1` |
| 49 | 15 | `InitEnvironment` | `stdlib/libs/std/env/native/env_wasm.c:43:16` |
| 50 | 15 | `CJ_ENV_SetEnv` | `stdlib/libs/std/env/native/env_wasm.c:147:9` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 19 | `FlatbufferNodeTranslator.getPrimitiveTypeKind` | `src/stdx/syntax/parser_impl.cj:749:13` |
| 2 | 19 | `SyntaxNodeImplTranslator.transAssignOpKind` | `src/stdx/syntax/syntax_node_impl_translator.cj:2189:13` |
| 3 | 18 | `MacroError.toString` | `src/stdx/actors/macros/macro_errors.cj:39:21` |
| 4 | 18 | `gateBlock` | `src/stdx/contract/macros/validation/type.cj:836:1` |
| 5 | 18 | `ClientStream.writeHeaders` | `src/stdx/net/http/stream_client.cj:561:13` |
| 6 | 18 | `Http2ClientEngineConn.readBody` | `src/stdx/net/http/stream_client.cj:1275:5` |
| 7 | 18 | `FlatbufferNodeTranslator.transFuncBody` | `src/stdx/syntax/parser_impl.cj:2800:5` |
| 8 | 18 | `FlatbufferNodeTranslator.transLitConst` | `src/stdx/syntax/parser_impl.cj:4730:13` |
| 9 | 18 | `SyntaxNodeImplTranslator.transStringLitConstExpr` | `src/stdx/syntax/syntax_node_impl_translator.cj:1938:13` |
| 10 | 17 | `CHIRDeserializerImpl.getValue` | `src/stdx/chir/deserialize.cj:696:13` |
| 11 | 17 | `Tar.extract` | `src/stdx/compress/tar/tar.cj:105:19` |
| 12 | 17 | `injectCtorInvariantsInTry` | `src/stdx/contract/macros/generate/constructor.cj:855:1` |
| 13 | 17 | `validateGhostToken` | `src/stdx/contract/macros/validation/type.cj:365:1` |
| 14 | 17 | `parseHeader` | `src/stdx/crypto/common/pem_parser.cj:130:1` |
| 15 | 17 | `handleEscape` | `src/stdx/encoding/json/native.cj:808:1` |
| 16 | 17 | `Form.init` | `src/stdx/encoding/url/form.cj:56:12` |
| 17 | 17 | `HttpClient1.request` | `src/stdx/net/http/http_client1_1.cj:56:12` |
| 18 | 17 | `HttpEngineConn1.checkResponseHeader` | `src/stdx/net/http/http_server1_1.cj:1051:5` |
| 19 | 17 | `HttpEngineConn1.writeResponse` | `src/stdx/net/http/http_server1_1.cj:1125:12` |
| 20 | 17 | `KeylessAcDecryptInit` | `src/stdx/net/tls/native/provider_asymcipher.c:300:12` |
| 21 | 17 | `FlatbufferNodeTranslator.transDecl` | `src/stdx/syntax/parser_impl.cj:1302:13` |
| 22 | 17 | `SyntaxNodeImplTranslator.transFuncDecl` | `src/stdx/syntax/syntax_node_impl_translator.cj:1132:13` |
| 23 | 16 | `SM4.encrypt` | `src/stdx/crypto/crypto/sm4.cj:507:12` |
| 24 | 16 | `parseJsonRawString` | `src/stdx/encoding/json/native.cj:720:1` |
| 25 | 16 | `handleEscape` | `src/stdx/encoding/json/native.cj:1368:9` |
| 26 | 16 | `innerParseIPv6` | `src/stdx/encoding/url/url_util.cj:622:1` |
| 27 | 16 | `Client.checkReq` | `src/stdx/net/http/client.cj:571:13` |
| 28 | 16 | `H2Error.fromCode` | `src/stdx/net/http/utils2_0.cj:197:12` |
| 29 | 16 | `ContextKey.configure` | `src/stdx/net/tls/context_cache.cj:83:5` |
| 30 | 16 | `KeylessMatch` | `src/stdx/net/tls/native/provider_keymgt.c:327:12` |
| 31 | 16 | `KeylessGetRsaParams` | `src/stdx/net/tls/native/provider_keymgt.c:401:12` |
| 32 | 16 | `EncodePss` | `src/stdx/net/tls/native/provider_signature.c:330:12` |
| 33 | 16 | `SignatureSchemeType.==` | `src/stdx/net/tls/tls_signature.cj:93:12` |
| 34 | 16 | `AssignExpr.getAssignOpPos` | `src/stdx/syntax/expr.cj:299:12` |
| 35 | 16 | `SeeingPrimitiveTypeAndDot` | `src/stdx/syntax/native/ParserSyntaxImpl.h:101:10` |
| 36 | 16 | `SyntaxNodeImplCreator.createModifierImpl` | `src/stdx/syntax/syntax_node_impl_creator.cj:341:12` |
| 37 | 16 | `SyntaxNodeImplCreator.createAssignExprImpl` | `src/stdx/syntax/syntax_node_impl_creator.cj:1250:12` |
| 38 | 16 | `SyntaxNodeImplTranslator.transModifier` | `src/stdx/syntax/syntax_node_impl_translator.cj:545:13` |
| 39 | 15 | `functionToString` | `src/stdx/chir/to_string_utils.cj:107:10` |
| 40 | 15 | `IntType.getByKind` | `src/stdx/chir/type.cj:1449:20` |
| 41 | 15 | `TarHeader.addPaxData` | `src/stdx/compress/tar/tar_header.cj:74:5` |
| 42 | 15 | `compoundOperator` | `src/stdx/contract/macros/generate/auxiliary.cj:447:1` |
| 43 | 15 | `markAssignmentsInRange` | `src/stdx/contract/macros/validation/type.cj:526:1` |
| 44 | 15 | `CJ_OpenSSL_SetPath` | `src/stdx/dynamicLoader/opensslSymbols.c:187:5` |
| 45 | 15 | `JsonReader.skip` | `src/stdx/encoding/json/stream/json_reader.cj:303:12` |
| 46 | 15 | `JsonReader.consumeSegment` | `src/stdx/encoding/json/stream/json_reader.cj:750:13` |
| 47 | 15 | `ClientStream.writeRequestBody` | `src/stdx/net/http/stream_client.cj:371:13` |
| 48 | 15 | `Stream.rstErrorDesciption` | `src/stdx/net/http/stream_server2_0.cj:343:13` |
| 49 | 15 | `HttpEngineConn2.checkAndSetRequestHeaders` | `src/stdx/net/http/stream_server2_0.cj:894:13` |
| 50 | 15 | `H2Error.code` | `src/stdx/net/http/utils2_0.cj:173:5` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 23 | `CompletionRequest.result` | `packages/lsp/server/src/Completion.cj:134:5` |
| 2 | 22 | `constructSourceLocations` | `packages/cjpm/src/config/cjmp.cj:1117:9` |
| 3 | 22 | `verifyNativeExeAndDynamicCheckContentsAndCorruptionRebuild` | `packages/cjpm/src/implement/build_parallel.cj:2309:1` |
| 4 | 22 | `Parser.value` | `packages/cjpm/src/toml/parser.cj:214:5` |
| 5 | 22 | `Parser.addContext` | `packages/cjpm/src/toml/parser.cj:481:5` |
| 6 | 22 | `HttpView.buildTypes` | `packages/cjprof/src/http.cj:108:5` |
| 7 | 22 | `SemanticDocument.Hover` | `packages/lsp/src/Semantics.cj:701:12` |
| 8 | 21 | `TestAnnotationScanner.scan` | `packages/cjcov/src/core/parsecov.cj:353:5` |
| 9 | 21 | `RegexPayloadCheck.text` | `packages/cjlint/src/RegexRules.cj:42:5` |
| 10 | 21 | `JNI_OnLoad` | `packages/cjprof/native/jni-bootstrap.c:15:24` |
| 11 | 21 | `SnapshotStore.rootDiff` | `packages/cjprof/src/snapshot.cj:235:5` |
| 12 | 21 | `MessageFramer.findResyncHeaderStart` | `packages/lsp/protocol/src/Framing.cj:42:13` |
| 13 | 21 | `CompletionIndex.collect` | `packages/lsp/src/Completion.cj:108:5` |
| 14 | 21 | `SemanticDocument.CheckCompletion` | `packages/lsp/src/Semantics.cj:648:12` |
| 15 | 20 | `JsonReader.stringValue` | `packages/cjlint/src/Json.cj:80:5` |
| 16 | 20 | `TestQualityAnalyzer.collectDecl` | `packages/cjlint/src/TestQualityRules.cj:303:13` |
| 17 | 20 | `appendCommandOptions` | `packages/cjpm/src/implement/build.cj:1095:1` |
| 18 | 20 | `Analysis.calculateRetained` | `packages/cjprof/src/analysis.cj:101:5` |
| 19 | 20 | `ProfileCache.save` | `packages/cjprof/src/cache.cj:48:12` |
| 20 | 19 | `NormalizedType` | `packages/cjcompat/src/Comparison.cj:9:1` |
| 21 | 19 | `SameExpr` | `packages/cjcompat/src/VariableRules.cj:23:9` |
| 22 | 19 | `serializationCall` | `packages/cjlint/src/SerializationRules.cj:62:1` |
| 23 | 19 | `ShadowCheck.leave` | `packages/cjlint/src/ShadowRules.cj:138:5` |
| 24 | 19 | `MetaData.deserialize` | `packages/cjpm/src/config/meta_data.cj:288:19` |
| 25 | 19 | `TomlInfo.replaceJsonEnvVars` | `packages/cjpm/src/config/toml.cj:179:12` |
| 26 | 19 | `record` | `packages/cjprof/src/record.cj:223:1` |
| 27 | 19 | `main` | `packages/cjtrace-recover/src/cjtrace-recover.cj:325:1` |
| 28 | 19 | `locateDefaultTag` | `packages/hle/src/tool/common.cj:423:9` |
| 29 | 19 | `CompletionRequest.syntaxItems` | `packages/lsp/server/src/Completion.cj:186:13` |
| 30 | 19 | `SemanticDocument.macroHover` | `packages/lsp/src/Semantics.cj:467:13` |
| 31 | 18 | `responsibilityLines` | `packages/cjlint/src/FunctionRules.cj:56:1` |
| 32 | 18 | `SerializationFlowCheck.collect` | `packages/cjlint/src/SerializationFlowRules.cj:84:5` |
| 33 | 18 | `SpawnMutexCheck.run` | `packages/cjlint/src/SpawnMutexRules.cj:217:5` |
| 34 | 18 | `FlowFunctionSpec.matches` | `packages/cjlint/src/TaintRules.cj:55:5` |
| 35 | 18 | `fileOperation` | `packages/cjlint/src/TemporaryFileRules.cj:6:1` |
| 36 | 18 | `checkResolvedBinary` | `packages/cjlint/src/TypeRules.cj:53:1` |
| 37 | 18 | `RequiresPackages.deserialize` | `packages/cjpm/src/config/cjc_dependency.cj:100:19` |
| 38 | 18 | `CJMPError.toString` | `packages/cjpm/src/config/cjmp.cj:1241:12` |
| 39 | 18 | `parseEachArgs` | `packages/cjpm/src/config/common_util.cj:261:1` |
| 40 | 18 | `TargetConfig.deserialize` | `packages/cjpm/src/config/target.cj:177:19` |
| 41 | 18 | `TomlInfo.deserialize` | `packages/cjpm/src/config/toml.cj:86:19` |
| 42 | 18 | `fileUri` | `packages/lsp/server/src/main.cj:101:1` |
| 43 | 18 | `SemanticDocument.renameAllowed` | `packages/lsp/src/Semantics.cj:610:13` |
| 44 | 17 | `restrictedNodeKeyword` | `packages/cjlint/src/RestrictedSyntaxRules.cj:42:1` |
| 45 | 17 | `shadowMembers` | `packages/cjlint/src/ShadowRules.cj:22:1` |
| 46 | 17 | `matchOption` | `packages/cjpm/src/command/common.cj:79:1` |
| 47 | 17 | `deserializeResolve` | `packages/cjpm/src/config/history.cj:218:1` |
| 48 | 17 | `Parser.replaceEscapes` | `packages/cjpm/src/toml/parser.cj:664:5` |
| 49 | 17 | `retainedSemanticOption` | `packages/lsp/server/src/Project.cj:9:9` |
| 50 | 17 | `ProjectCommand.readCommandMetadata` | `packages/lsp/server/src/Project.cj:60:20` |
