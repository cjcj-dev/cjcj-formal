# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 138 | 4,714 | 3,506 | 92 | 1,116 | 0 | 23.67% | 12,968 | 5,710 |
| cjcj | 24 | 797 | 25,054 | 21,880 | 540 | 2,612 | 22 | 10.51% | 93,809 | 61,336 |
| cangjie-runtime | 49 | 568 | 14,057 | 12,401 | 260 | 1,211 | 185 | 9.93% | 24,059 | 16,572 |
| cangjie-stdx | 48 | 355 | 8,753 | 7,311 | 112 | 998 | 332 | 15.19% | 19,157 | 11,006 |
| cjcj-tools | 10 | 238 | 3,315 | 2,645 | 125 | 545 | 0 | 16.44% | 14,979 | 8,518 |
| **合计** | 145 | 2,096 | 55,893 | 47,743 | 1,129 | 6,482 | 539 | 12.56% | 164,972 | 103,142 |

仅统计有函数体的实现时，共 52,965 个，其中 L0 45,021 个、L1 1,049 个、L2 6,356 个、L3 539 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 187 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。135 个套件有可定位的正向验证与负对照记录。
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
| 1 | 15 | `dcParsePath` | `packages/rt_eh/src/demangle_decompress.cj:774:1` |
| 2 | 15 | `dmDemangle` | `packages/rt_eh/src/demangler.cj:1074:1` |
| 3 | 15 | `omTypeIsOptionLikeUnassociatedCtor` | `packages/rt_loader/src/reflect_runtime.cj:397:8` |
| 4 | 15 | `loaderGetAssociatedValues` | `packages/rt_loader/src/reflect_runtime.cj:547:8` |
| 5 | 15 | `timEnumInterfacesImpl` | `packages/rt_loader/src/type_info_manager.cj:2343:1` |
| 6 | 15 | `widthMulDiv` | `packages/rt_sched/width_ctl.cj:154:8` |
| 7 | 14 | `rtApiInitRunTypeMap` | `packages/rt_api/src/rt_base_os.cj:424:8` |
| 8 | 14 | `rtApiFormatPrettyOrderInfo` | `packages/rt_api/src/rt_base_os.cj:1361:8` |
| 9 | 14 | `dmDecompress` | `packages/rt_eh/src/demangle_decompress.cj:823:1` |
| 10 | 14 | `tiIsAny` | `packages/rt_loader/src/type_info.cj:270:1` |
| 11 | 14 | `timParseStaticEnumCtor` | `packages/rt_loader/src/type_info_manager.cj:676:1` |
| 12 | 14 | `timMarkDependents` | `packages/rt_loader/src/type_info_manager.cj:807:1` |
| 13 | 14 | `netDarwinSockOptFromLinux` | `packages/rt_net/src/net_pal_darwin.cj:135:8` |
| 14 | 14 | `cjthreadFree` | `packages/rt_sched/sched_live.cj:1906:1` |
| 15 | 14 | `schedLiveMccGetAllThreadSnapshot` | `packages/rt_sched/sched_live.cj:6742:8` |
| 16 | 14 | `parseStatField` | `packages/rt_sched/width_ctl.cj:676:1` |
| 17 | 14 | `zCopyRefs` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:750:1` |
| 18 | 13 | `rtApiHasCommandInjection` | `packages/rt_api/src/rt_base_os.cj:1076:8` |
| 19 | 13 | `dcSpanFunc` | `packages/rt_eh/src/demangle_decompress.cj:608:1` |
| 20 | 13 | `ehDumpTrace` | `packages/rt_eh/src/stack_stream.cj:610:8` |
| 21 | 13 | `dynIndexImagePackages` | `packages/rt_loader/src/dynamic_loader.cj:287:1` |
| 22 | 13 | `loaderGetSubPackages` | `packages/rt_loader/src/dynamic_loader.cj:1829:8` |
| 23 | 13 | `findExtensionDataInHierarchy` | `packages/rt_loader/src/type_info.cj:204:1` |
| 24 | 13 | `loaderTypeInfoGetMethodOuterTI` | `packages/rt_loader/src/type_info.cj:509:8` |
| 25 | 13 | `timCopyReflectInfo` | `packages/rt_loader/src/type_info_manager.cj:974:1` |
| 26 | 13 | `timSatisfiesConstraint` | `packages/rt_loader/src/type_info_manager.cj:2467:1` |
| 27 | 13 | `netSockCreate` | `packages/rt_net/src/sock_core.cj:239:8` |
| 28 | 13 | `stableStackCommitGrow` | `packages/rt_sched/cjthread.cj:448:8` |
| 29 | 13 | `isStdCoreAnyName` | `packages/rt_wasm/wasm_typeinfo.cj:776:1` |
| 30 | 13 | `zMccAssignGeneric` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:1003:8` |
| 31 | 13 | `zRuntimeHeapShutdown` | `packages/rt_zgc_cycle/src/z_mcc_runtime.cj:490:8` |
| 32 | 12 | `rtSnapshot` | `packages/rt_api/src/rt_apply.cj:251:1` |
| 33 | 12 | `rtApiParseLogLevel` | `packages/rt_api/src/rt_base_os.cj:1038:8` |
| 34 | 12 | `timNormalizeQualifiedName` | `packages/rt_loader/src/type_info_manager.cj:2124:1` |
| 35 | 12 | `timFindTypeInfoByExactName` | `packages/rt_loader/src/type_info_manager.cj:2160:1` |
| 36 | 12 | `timFindTypeTemplateByExactName` | `packages/rt_loader/src/type_info_manager.cj:2204:1` |
| 37 | 12 | `streamRead` | `packages/rt_net/src/iouring_worker.cj:684:1` |
| 38 | 12 | `LsdaHeaderView.readCatchTypeInfo` | `packages/rt_obj/eh_lsda.cj:197:19` |
| 39 | 12 | `stableStackInit` | `packages/rt_sched/cjthread.cj:325:8` |
| 40 | 12 | `schedApplyConfigV1` | `packages/rt_sched/sched_live.cj:6253:1` |
| 41 | 12 | `schedLiveInitCJRuntime` | `packages/rt_sched/sched_live.cj:6291:8` |
| 42 | 12 | `schedLiveCaptureThreadSnapshot` | `packages/rt_sched/sched_live.cj:6678:8` |
| 43 | 12 | `zClearWeakReferences` | `packages/rt_zgc_cycle/src/z_mcc_runtime.cj:1553:1` |
| 44 | 12 | `zStressTriggerRefill` | `packages/rt_zgc_cycle/src/z_mutator.cj:497:1` |
| 45 | 12 | `zVerifiedRoot` | `packages/rt_zgc_cycle/src/z_mutator.cj:898:1` |
| 46 | 11 | `rtApiOsPathBaseName` | `packages/rt_api/src/rt_base_os.cj:583:8` |
| 47 | 11 | `rtApiCStrFindSubstr` | `packages/rt_api/src/rt_base_os.cj:662:8` |
| 48 | 11 | `rtApiParseFlagFromEnv` | `packages/rt_api/src/rt_base_os.cj:842:8` |
| 49 | 11 | `rtApiFormatPrettyOrderMathNano` | `packages/rt_api/src/rt_base_os.cj:1405:8` |
| 50 | 11 | `dcNamePath` | `packages/rt_eh/src/demangle_decompress.cj:731:1` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 119 | `Lexer.CheckUnicodeSecurity` | `packages/lex/src/Lexer.cj:1006:13` |
| 2 | 81 | `LookupCoreIntrinsicKind` | `packages/chir/src/IntrinsicKind.cj:527:8` |
| 3 | 77 | `DemanglerTypeKind.==` | `packages/mangle/src/Demangler.cj:69:12` |
| 4 | 74 | `ArenaConstAnalysis.Evaluate` | `packages/chir/src/opt/ArenaConstAnalysis.cj:486:13` |
| 5 | 71 | `Collector.BuildSymbolTable` | `packages/sema/src/Collector.cj:39:12` |
| 6 | 69 | `Collector.AssignDispatchedNode` | `packages/sema/src/Collector.cj:1018:13` |
| 7 | 68 | `ArenaAST2CHIR.FaithfulStdPackageMangle` | `packages/chir/src/translate/ArenaAST2CHIR.cj:4252:13` |
| 8 | 67 | `InitializationChecker.CheckInitialization` | `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:608:13` |
| 9 | 63 | `ArenaClosureConversionPass.TryInlineLambda` | `packages/chir/src/opt/ArenaClosureConversion.cj:1007:13` |
| 10 | 59 | `ArenaBytecodeBody.Instruction` | `packages/chir/src/bchir/ChirArena2BCHIR.cj:422:13` |
| 11 | 59 | `ArenaClosureConversionPass.ReconcileABIAll` | `packages/chir/src/opt/ArenaClosureConversion.cj:3554:13` |
| 12 | 58 | `LowerArkTSClasses` | `packages/sema/src/NativeFFI/ArkTS/BeforeBodyTypeCheck/LowerClasses.cj:227:8` |
| 13 | 55 | `ArenaAST2CHIR.BuildArenaPackageWithStats` | `packages/chir/src/translate/ArenaAST2CHIR.cj:952:12` |
| 14 | 53 | `ArenaEscapeGraph.Visit` | `packages/chir/src/opt/ArenaEscapeAnalysis.cj:778:13` |
| 15 | 52 | `AttributeIndex` | `packages/chir/src/Enums.cj:166:8` |
| 16 | 52 | `AttributeName` | `packages/chir/src/Enums.cj:222:8` |
| 17 | 52 | `ArenaClosureConversionPass.ConvertBodyTypesParallel` | `packages/chir/src/opt/ArenaClosureConversion.cj:2837:13` |
| 18 | 51 | `PerformDesugarAfterTypeCheck` | `packages/sema/src/Desugar/AfterTypeCheck.cj:57:8` |
| 19 | 49 | `ArenaClosureConversionPass.ConvertInstructionsParallel` | `packages/chir/src/opt/ArenaClosureConversion.cj:2535:13` |
| 20 | 49 | `ArenaClosureConversionPass.ConvertBodyTypesFast` | `packages/chir/src/opt/ArenaClosureConversion.cj:2994:13` |
| 21 | 49 | `ArenaConstAnalysis.Visit` | `packages/chir/src/opt/ArenaConstAnalysis.cj:610:13` |
| 22 | 49 | `ArenaFunctionInline.TryInlineInternal` | `packages/chir/src/opt/ArenaFunctionInline.cj:392:13` |
| 23 | 49 | `ArenaRulesChecking.CheckExpression` | `packages/chir/src/opt/ArenaRulesChecking.cj:581:13` |
| 24 | 48 | `ArenaRangeAnalysis.Walk` | `packages/chir/src/opt/ArenaRangeAnalysis.cj:1610:13` |
| 25 | 47 | `GetDiagnoseCategory` | `packages/basic/src/DiagKindRefactor.cj:1079:8` |
| 26 | 47 | `WasmJsExportRecord.init` | `packages/sema/src/NativeFFI/WasmJS/WasmJsExportRecord.cj:193:13` |
| 27 | 47 | `PrepareTyArgsSynthesis` | `packages/sema/src/TypeCheckCall.cj:2832:9` |
| 28 | 46 | `ArenaLocalArrayElementTypes.CollectExactTypes` | `packages/chir/src/opt/ArenaTypeAnalysis.cj:1157:13` |
| 29 | 46 | `Translator.TranslateMemberAccessAsLeftValue` | `packages/chir/src/translate/TranslatorAssignment.cj:526:14` |
| 30 | 45 | `ResolveX86RegSpec` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:60:9` |
| 31 | 44 | `RebindArenaPipelineMetadata` | `packages/chir/src/opt/ArenaLatePasses.cj:1136:8` |
| 32 | 44 | `ArenaArrayNames.ArrayMethod` | `packages/chir/src/opt/ArenaRangeAnalysis.cj:271:5` |
| 33 | 44 | `ExternDesugaring.ConvertOperands` | `packages/sema/src/TypeCheckExpr/ExternDesugaring.cj:141:13` |
| 34 | 44 | `EvaluateAsmConstExprImpl` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:479:9` |
| 35 | 44 | `IsFieldOperator` | `packages/sema/src/TypeCheckUtil.cj:517:8` |
| 36 | 44 | `TypeCheckerImpl.EstimateLayoutLowerBound` | `packages/sema/src/Utils.cj:317:13` |
| 37 | 43 | `LowerMethod` | `packages/sema/src/NativeFFI/ArkTS/BeforeBodyTypeCheck/LowerClasses.cj:96:9` |
| 38 | 43 | `JsStructBridges.prepare` | `packages/sema/src/NativeFFI/WasmJS/StructMembers.cj:46:5` |
| 39 | 42 | `Translator.TranslateASTNode` | `packages/chir/src/translate/TranslatorCore.cj:573:19` |
| 40 | 42 | `CheckInlineBody` | `packages/sema/src/CheckFuncInline.cj:185:9` |
| 41 | 42 | `GenerateExtendGenericTypeMapping` | `packages/sema/src/TypeCheckCall.cj:2220:9` |
| 42 | 42 | `ValidateAndLowerTemplate` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:724:9` |
| 43 | 41 | `AnnotationKindName` | `packages/sema/src/CJMP/CheckCJMPAnnotations.cj:9:9` |
| 44 | 41 | `JsForeignBridges.prepare` | `packages/sema/src/NativeFFI/WasmJS/ForeignMembers.cj:55:5` |
| 45 | 41 | `JsValueBridges.prepare` | `packages/sema/src/NativeFFI/WasmJS/ManagedValues.cj:77:5` |
| 46 | 40 | `ArenaStaticCallConstraints.FlushDeferredReports` | `packages/chir/src/ArenaRuntimeChecks.cj:247:5` |
| 47 | 39 | `ToExprKind` | `packages/chir/src/Enums.cj:735:8` |
| 48 | 39 | `ArenaRangeAnalysis.SnapshotIndex` | `packages/chir/src/opt/ArenaRangeAnalysis.cj:1034:13` |
| 49 | 39 | `ArenaRulesChecking.CollectDead` | `packages/chir/src/opt/ArenaRulesChecking.cj:655:13` |
| 50 | 39 | `ArenaAST2CHIR.CollectLocalConstDecl` | `packages/chir/src/translate/ArenaAST2CHIR.cj:2657:13` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 30 | `HashMap.[]` | `stdlib/libs/std/collection/hash_map.cj:4108:12` |
| 2 | 28 | `StringBuilder.append` | `stdlib/libs/std/core/string_builder.cj:559:12` |
| 3 | 28 | `CJ_WasiRealPath` | `stdlib/libs/std/fs/native/wasi_realpath.h:26:21` |
| 4 | 27 | `HashMap.add` | `stdlib/libs/std/collection/hash_map.cj:1828:20` |
| 5 | 27 | `HashMap.addIfAbsent` | `stdlib/libs/std/collection/hash_map.cj:2739:20` |
| 6 | 26 | `FormatSpecifier.fmtInteger` | `stdlib/libs/std/convert/formattable.cj:694:5` |
| 7 | 25 | `createFuncParam` | `stdlib/libs/std/ast/parse_decl.cj:402:1` |
| 8 | 25 | `StringWriter.write` | `stdlib/libs/std/io/string_writer.cj:291:12` |
| 9 | 25 | `Array.getPartition` | `stdlib/libs/std/sort/unstable_sort.cj:150:13` |
| 10 | 24 | `floatComparatorIsDescending` | `stdlib/libs/std/collection/array_list.cj:2413:1` |
| 11 | 24 | `HashMap.replaceReentrant` | `stdlib/libs/std/collection/hash_map.cj:2352:13` |
| 12 | 24 | `pow` | `stdlib/libs/std/math/math_funcs_cjnative.cj:744:8` |
| 13 | 23 | `createConstructor` | `stdlib/libs/std/ast/parse_node.cj:700:1` |
| 14 | 22 | `getOperaterKindOrIdentTokens` | `stdlib/libs/std/ast/common.cj:40:1` |
| 15 | 22 | `skipInterpolationHole` | `stdlib/libs/std/ast/common.cj:210:1` |
| 16 | 22 | `ThisParam.init` | `stdlib/libs/std/ast/decls.cj:1835:12` |
| 17 | 22 | `CJ_CORE_FastPowerDoubleInt64` | `stdlib/libs/std/core/native/math.c:13:15` |
| 18 | 22 | `CJ_CORE_FastPowerFloatInt32` | `stdlib/libs/std/core/native/math.c:50:14` |
| 19 | 22 | `FastStrstr` | `stdlib/libs/std/core/native/string_SIMD.c:287:9` |
| 20 | 22 | `bodyDecl` | `stdlib/libs/std/deriving/resolve/blocks.cj:81:8` |
| 21 | 22 | `countUncRootSegments` | `stdlib/libs/std/fs/utils.cj:357:1` |
| 22 | 22 | `countUncRootSegments` | `stdlib/libs/std/fs/utils.cj:403:1` |
| 23 | 22 | `String.trimInternal` | `stdlib/libs/std/unicode/unicode_extension.cj:3916:13` |
| 24 | 22 | `isFullWidth` | `stdlib/libs/std/unittest/common/unicode.cj:16:9` |
| 25 | 22 | `verifyExhaustiveOrderedIteration` | `stdlib/libs/std/unittest/mock/verify_ordered.cj:71:1` |
| 26 | 21 | `HashMap.containsReentrant` | `stdlib/libs/std/collection/hash_map.cj:3529:13` |
| 27 | 21 | `getRootLen` | `stdlib/libs/std/fs/utils.cj:449:1` |
| 28 | 21 | `getRootLen` | `stdlib/libs/std/fs/utils.cj:506:1` |
| 29 | 21 | `optionLevel` | `stdlib/libs/std/net/native/net_wasip2.c:478:12` |
| 30 | 20 | `TokenKind.opPrecedence` | `stdlib/libs/std/ast/token_kind.cj:1041:5` |
| 31 | 20 | `FormatSpecifier.fmtFloat` | `stdlib/libs/std/convert/formattable.cj:755:5` |
| 32 | 20 | `InitHandle` | `stdlib/libs/std/process/native/process_ffi_win.c:306:13` |
| 33 | 20 | `escapeArgument` | `stdlib/libs/std/process/process.cj:752:1` |
| 34 | 19 | `createMacroExpand` | `stdlib/libs/std/ast/parse_node.cj:386:1` |
| 35 | 19 | `Array.queryGT` | `stdlib/libs/std/collection/array_list.cj:3588:5` |
| 36 | 19 | `Array.queryLT` | `stdlib/libs/std/collection/array_list.cj:3642:5` |
| 37 | 19 | `formatFixedFromUInt64` | `stdlib/libs/std/convert/formattable.cj:1399:9` |
| 38 | 19 | `DeleteTree` | `stdlib/libs/std/fs/native/file_system_win.c:825:17` |
| 39 | 19 | `TypeInfo.parseGeneric` | `stdlib/libs/std/reflect/type_info_cjnative.cj:379:20` |
| 40 | 19 | `BytePattern.next` | `stdlib/libs/std/regex/regex.cj:123:5` |
| 41 | 19 | `Array.mergeFromLeft` | `stdlib/libs/std/sort/stable_sort.cj:916:13` |
| 42 | 19 | `Array.mergeFromRight` | `stdlib/libs/std/sort/stable_sort.cj:1029:13` |
| 43 | 19 | `FormatType.checkLength` | `stdlib/libs/std/time/format.cj:75:5` |
| 44 | 19 | `PerfCounter.asRaw` | `stdlib/libs/std/unittest/measurements.cj:366:5` |
| 45 | 19 | `PerfCounter.unit` | `stdlib/libs/std/unittest/measurements.cj:389:5` |
| 46 | 19 | `PerfCounter.toString` | `stdlib/libs/std/unittest/measurements.cj:412:12` |
| 47 | 19 | `PerfCounter.description` | `stdlib/libs/std/unittest/measurements.cj:435:5` |
| 48 | 19 | `parseStubCall` | `stdlib/libs/std/unittest/mock/mockmacro/parse_stub.cj:32:1` |
| 49 | 19 | `verifyUnordered` | `stdlib/libs/std/unittest/mock/verify_unordered.cj:12:1` |
| 50 | 18 | `String.toTokens` | `stdlib/libs/std/ast/totokens.cj:171:12` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 27 | `CHIRDeserializerImpl.run` | `src/stdx/chir/deserialize.cj:61:5` |
| 2 | 27 | `tryParseJsonIntFast` | `src/stdx/encoding/json/native.cj:487:1` |
| 3 | 27 | `KeylessAcDecrypt` | `src/stdx/net/tls/native/provider_asymcipher.c:381:12` |
| 4 | 27 | `SyntaxNodeImplTranslator.transBinaryOpKind` | `src/stdx/syntax/syntax_node_impl_translator.cj:2237:13` |
| 5 | 25 | `CHIRDeserializerImpl.deserializeExpression` | `src/stdx/chir/deserialize.cj:1459:13` |
| 6 | 25 | `CHIRSerializerImpl.convertToMemoryData` | `src/stdx/chir/serialize.cj:1486:5` |
| 7 | 24 | `BinaryExpr.getOperatorPos` | `src/stdx/syntax/expr.cj:471:12` |
| 8 | 24 | `DporPopDriver.pushSibling` | `src/stdx/unittest/concurrent/dpor_pop.cj:1083:13` |
| 9 | 23 | `collectCaseBindings` | `src/stdx/contract/macros/tokens/tokens.cj:696:1` |
| 10 | 22 | `CHIRDeserializerImpl.getType` | `src/stdx/chir/deserialize.cj:248:13` |
| 11 | 22 | `fake_info_formatter` | `src/stdx/fuzz/native/fake_stacktrace_printer.c:15:6` |
| 12 | 21 | `CHIRDeserializerImpl.getBasicTypeFromBuilder` | `src/stdx/chir/deserialize.cj:182:13` |
| 13 | 21 | `TarEntryType.==` | `src/stdx/compress/tar/tar_entry_type.cj:36:12` |
| 14 | 21 | `HttpEngineConn2.checkAndSetPseudoHeaders` | `src/stdx/net/http/stream_server2_0.cj:815:13` |
| 15 | 21 | `DporPopDriver.pushChild` | `src/stdx/unittest/concurrent/dpor_pop.cj:904:13` |
| 16 | 20 | `Type.isBuiltinType` | `src/stdx/chir/type.cj:388:12` |
| 17 | 20 | `Tar.checkSymbolicLinkTarget` | `src/stdx/compress/tar/tar.cj:188:20` |
| 18 | 20 | `TarEntryType.toString` | `src/stdx/compress/tar/tar_entry_type.cj:61:12` |
| 19 | 20 | `TarEntryType.flag` | `src/stdx/compress/tar/tar_entry_type.cj:85:12` |
| 20 | 20 | `X509Blob.init` | `src/stdx/crypto/x509/der_cert.cj:80:5` |
| 21 | 20 | `multipartBoundary` | `src/stdx/net/http/http_handler.cj:421:1` |
| 22 | 20 | `canonicalPath` | `src/stdx/net/http/utils.cj:94:1` |
| 23 | 20 | `SyntaxNodeImplCreator.createAtomicTypeImpl` | `src/stdx/syntax/syntax_node_impl_creator.cj:2551:12` |
| 24 | 20 | `SyntaxNodeImplTranslator.transAtomicType` | `src/stdx/syntax/syntax_node_impl_translator.cj:3493:13` |
| 25 | 19 | `parseIPv6` | `src/stdx/encoding/url/url_util.cj:559:1` |
| 26 | 19 | `FlatbufferNodeTranslator.getPrimitiveTypeKind` | `src/stdx/syntax/parser_impl.cj:749:13` |
| 27 | 19 | `SyntaxNodeImplTranslator.transAssignOpKind` | `src/stdx/syntax/syntax_node_impl_translator.cj:2189:13` |
| 28 | 18 | `MacroError.toString` | `src/stdx/actors/macros/macro_errors.cj:39:21` |
| 29 | 18 | `gateBlock` | `src/stdx/contract/macros/validation/type.cj:836:1` |
| 30 | 18 | `ClientStream.writeHeaders` | `src/stdx/net/http/stream_client.cj:561:13` |
| 31 | 18 | `Http2ClientEngineConn.readBody` | `src/stdx/net/http/stream_client.cj:1275:5` |
| 32 | 18 | `FlatbufferNodeTranslator.transFuncBody` | `src/stdx/syntax/parser_impl.cj:2800:5` |
| 33 | 18 | `FlatbufferNodeTranslator.transLitConst` | `src/stdx/syntax/parser_impl.cj:4730:13` |
| 34 | 18 | `SyntaxNodeImplTranslator.transStringLitConstExpr` | `src/stdx/syntax/syntax_node_impl_translator.cj:1938:13` |
| 35 | 17 | `CHIRDeserializerImpl.getValue` | `src/stdx/chir/deserialize.cj:696:13` |
| 36 | 17 | `Tar.extract` | `src/stdx/compress/tar/tar.cj:105:19` |
| 37 | 17 | `injectCtorInvariantsInTry` | `src/stdx/contract/macros/generate/constructor.cj:855:1` |
| 38 | 17 | `validateGhostToken` | `src/stdx/contract/macros/validation/type.cj:365:1` |
| 39 | 17 | `parseHeader` | `src/stdx/crypto/common/pem_parser.cj:130:1` |
| 40 | 17 | `handleEscape` | `src/stdx/encoding/json/native.cj:808:1` |
| 41 | 17 | `Form.init` | `src/stdx/encoding/url/form.cj:56:12` |
| 42 | 17 | `HttpClient1.request` | `src/stdx/net/http/http_client1_1.cj:56:12` |
| 43 | 17 | `HttpEngineConn1.checkResponseHeader` | `src/stdx/net/http/http_server1_1.cj:1051:5` |
| 44 | 17 | `HttpEngineConn1.writeResponse` | `src/stdx/net/http/http_server1_1.cj:1125:12` |
| 45 | 17 | `KeylessAcDecryptInit` | `src/stdx/net/tls/native/provider_asymcipher.c:300:12` |
| 46 | 17 | `FlatbufferNodeTranslator.transDecl` | `src/stdx/syntax/parser_impl.cj:1302:13` |
| 47 | 17 | `SyntaxNodeImplTranslator.transFuncDecl` | `src/stdx/syntax/syntax_node_impl_translator.cj:1132:13` |
| 48 | 16 | `SM4.encrypt` | `src/stdx/crypto/crypto/sm4.cj:507:12` |
| 49 | 16 | `parseJsonRawString` | `src/stdx/encoding/json/native.cj:720:1` |
| 50 | 16 | `handleEscape` | `src/stdx/encoding/json/native.cj:1368:9` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 28 | `publicHardcodedIp` | `packages/cjlint/src/AddressRules.cj:9:1` |
| 2 | 27 | `ElfImage.init` | `packages/cjprof/src/elf.cj:42:5` |
| 3 | 27 | `toCJType` | `packages/hle/src/tool/type_conversion.cj:66:9` |
| 4 | 27 | `ProjectGraph.init` | `packages/lsp/server/src/Project.cj:164:5` |
| 5 | 26 | `handleCompilerFlags` | `packages/cjpm/src/command/compiler_flags.cj:35:1` |
| 6 | 26 | `deserializePackage` | `packages/cjpm/src/config/package.cj:102:1` |
| 7 | 26 | `stripDecimalLeadingZeros` | `packages/hle/src/tool/common.cj:326:9` |
| 8 | 25 | `ImmutableCheck.scan` | `packages/cjlint/src/ImmutableRules.cj:196:5` |
| 9 | 25 | `LockOrderCheck.finish` | `packages/cjlint/src/LockOrderRules.cj:139:5` |
| 10 | 25 | `compilerFlagsForTarget` | `packages/cjpm/src/implement/build.cj:1046:1` |
| 11 | 25 | `ITEMTYPE.toString` | `packages/cjpm/src/toml/lex_item.cj:64:12` |
| 12 | 25 | `main` | `packages/hle/src/main.cj:100:1` |
| 13 | 25 | `parseFile` | `packages/hle/src/main.cj:421:1` |
| 14 | 25 | `main` | `packages/lsp/server/src/main.cj:860:1` |
| 15 | 24 | `LogInputCheck.payload` | `packages/cjlint/src/LogInputRules.cj:73:5` |
| 16 | 24 | `ShortCircuitCheck.operand` | `packages/cjlint/src/ShortCircuitRules.cj:58:5` |
| 17 | 24 | `GlobalConfig.scanTypeForAnonymousInterface` | `packages/hle/src/tool/global_config.cj:382:13` |
| 18 | 23 | `LogInputCheck.run` | `packages/cjlint/src/LogInputRules.cj:163:5` |
| 19 | 23 | `restrictedSyntaxName` | `packages/cjlint/src/RestrictedSyntaxRules.cj:8:1` |
| 20 | 23 | `checkDeserialization` | `packages/cjlint/src/SerializationRules.cj:152:1` |
| 21 | 23 | `ShortCircuitCheck.functionEffect` | `packages/cjlint/src/ShortCircuitRules.cj:10:5` |
| 22 | 23 | `splitOptionTokens` | `packages/cjpm/src/implement/build.cj:624:9` |
| 23 | 23 | `mkUnittestArgs` | `packages/cjpm/src/implement/test.cj:804:1` |
| 24 | 23 | `LexStateMachine.lexValue` | `packages/cjpm/src/toml/lex_state.cj:358:12` |
| 25 | 23 | `parseCli` | `packages/cjprof/src/cli.cj:26:1` |
| 26 | 23 | `CompletionRequest.result` | `packages/lsp/server/src/Completion.cj:134:5` |
| 27 | 22 | `constructSourceLocations` | `packages/cjpm/src/config/cjmp.cj:1117:9` |
| 28 | 22 | `verifyNativeExeAndDynamicCheckContentsAndCorruptionRebuild` | `packages/cjpm/src/implement/build_parallel.cj:2309:1` |
| 29 | 22 | `Parser.value` | `packages/cjpm/src/toml/parser.cj:214:5` |
| 30 | 22 | `Parser.addContext` | `packages/cjpm/src/toml/parser.cj:481:5` |
| 31 | 22 | `HttpView.buildTypes` | `packages/cjprof/src/http.cj:108:5` |
| 32 | 22 | `SemanticDocument.Hover` | `packages/lsp/src/Semantics.cj:701:12` |
| 33 | 21 | `TestAnnotationScanner.scan` | `packages/cjcov/src/core/parsecov.cj:353:5` |
| 34 | 21 | `RegexPayloadCheck.text` | `packages/cjlint/src/RegexRules.cj:42:5` |
| 35 | 21 | `JNI_OnLoad` | `packages/cjprof/native/jni-bootstrap.c:15:24` |
| 36 | 21 | `SnapshotStore.rootDiff` | `packages/cjprof/src/snapshot.cj:235:5` |
| 37 | 21 | `MessageFramer.findResyncHeaderStart` | `packages/lsp/protocol/src/Framing.cj:42:13` |
| 38 | 21 | `CompletionIndex.collect` | `packages/lsp/src/Completion.cj:108:5` |
| 39 | 21 | `SemanticDocument.CheckCompletion` | `packages/lsp/src/Semantics.cj:648:12` |
| 40 | 20 | `JsonReader.stringValue` | `packages/cjlint/src/Json.cj:80:5` |
| 41 | 20 | `TestQualityAnalyzer.collectDecl` | `packages/cjlint/src/TestQualityRules.cj:303:13` |
| 42 | 20 | `appendCommandOptions` | `packages/cjpm/src/implement/build.cj:1095:1` |
| 43 | 20 | `Analysis.calculateRetained` | `packages/cjprof/src/analysis.cj:101:5` |
| 44 | 20 | `ProfileCache.save` | `packages/cjprof/src/cache.cj:48:12` |
| 45 | 19 | `NormalizedType` | `packages/cjcompat/src/Comparison.cj:9:1` |
| 46 | 19 | `SameExpr` | `packages/cjcompat/src/VariableRules.cj:23:9` |
| 47 | 19 | `serializationCall` | `packages/cjlint/src/SerializationRules.cj:62:1` |
| 48 | 19 | `ShadowCheck.leave` | `packages/cjlint/src/ShadowRules.cj:138:5` |
| 49 | 19 | `MetaData.deserialize` | `packages/cjpm/src/config/meta_data.cj:288:19` |
| 50 | 19 | `TomlInfo.replaceJsonEnvVars` | `packages/cjpm/src/config/toml.cj:179:12` |
