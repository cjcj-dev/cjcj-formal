# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 138 | 4,714 | 3,546 | 91 | 1,077 | 0 | 22.85% | 12,968 | 6,465 |
| cjcj | 24 | 797 | 25,054 | 21,950 | 538 | 2,544 | 22 | 10.24% | 93,809 | 64,327 |
| cangjie-runtime | 49 | 568 | 14,057 | 12,413 | 260 | 1,199 | 185 | 9.85% | 24,059 | 16,955 |
| cangjie-stdx | 48 | 355 | 8,753 | 7,322 | 112 | 987 | 332 | 15.07% | 19,157 | 11,361 |
| cjcj-tools | 10 | 238 | 3,315 | 2,661 | 125 | 529 | 0 | 15.96% | 14,979 | 9,077 |
| **合计** | 145 | 2,096 | 55,893 | 47,892 | 1,126 | 6,336 | 539 | 12.30% | 164,972 | 108,185 |

仅统计有函数体的实现时，共 52,965 个，其中 L0 45,170 个、L1 1,046 个、L2 6,210 个、L3 539 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 183 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。132 个套件有可定位的正向验证与负对照记录。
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
| 1 | 32 | `rtResolveGenericType` | `packages/rt_api/src/rt_apply.cj:181:1` |
| 2 | 25 | `loaderGetOrCreateTypeInfoForReflect` | `packages/rt_loader/src/type_info_manager.cj:1556:8` |
| 3 | 24 | `isTupleTypeOfImpl` | `packages/rt_wasm/wasm_typeinfo.cj:1136:1` |
| 4 | 23 | `dcType` | `packages/rt_eh/src/demangle_decompress.cj:487:1` |
| 5 | 23 | `dmNested` | `packages/rt_eh/src/demangler.cj:672:1` |
| 6 | 23 | `LsdaHeaderView.matchActionChain` | `packages/rt_obj/eh_lsda.cj:256:19` |
| 7 | 22 | `dmOperator` | `packages/rt_eh/src/demangle_text.cj:353:1` |
| 8 | 21 | `rtEnumWord` | `packages/rt_api/src/rt_apply.cj:293:1` |
| 9 | 21 | `loaderIsTupleTypeOf` | `packages/rt_loader/src/type_info_manager.cj:2054:8` |
| 10 | 20 | `loaderRegisterImagePrepared` | `packages/rt_loader/src/image_registry.cj:698:1` |
| 11 | 20 | `timRecordTiLocked` | `packages/rt_loader/src/type_info_manager.cj:393:1` |
| 12 | 20 | `typeInfoIsClassSubTypeEh` | `packages/rt_obj/object_header.cj:1165:15` |
| 13 | 20 | `pollOwned` | `packages/rt_sched/netpoll_live.cj:513:1` |
| 14 | 20 | `getMethodOuterTiLocked` | `packages/rt_wasm/wasm_typeinfo.cj:1051:1` |
| 15 | 19 | `dmPrimitive` | `packages/rt_eh/src/demangle_text.cj:463:1` |
| 16 | 18 | `rtApiLiveGetTaskRetWithTimeout` | `packages/rt_api/src/rt_live_api.cj:907:8` |
| 17 | 18 | `loaderGetTypeInfoAnnotations` | `packages/rt_loader/src/reflect_runtime.cj:159:8` |
| 18 | 18 | `timFindExtensionDataAny` | `packages/rt_loader/src/type_info_manager.cj:1695:1` |
| 19 | 18 | `netSockBind` | `packages/rt_net/src/sock_core.cj:280:8` |
| 20 | 18 | `__muloti4` | `packages/rt_wasm/wasm_eh_reactor_jspi.cj:1577:8` |
| 21 | 18 | `typeSize` | `packages/rt_wasm/wasm_typeinfo.cj:160:1` |
| 22 | 17 | `rtSigCodeNameId` | `packages/rt_api/src/rt_signal_mutator.cj:238:8` |
| 23 | 17 | `dcIsPrimitiveType` | `packages/rt_eh/src/demangle_decompress.cj:475:1` |
| 24 | 17 | `dmByPrefix` | `packages/rt_eh/src/demangler.cj:930:1` |
| 25 | 17 | `tiIsObject` | `packages/rt_loader/src/type_info.cj:290:1` |
| 26 | 17 | `winWaitReady` | `packages/rt_net/src/schdfd.cj:728:1` |
| 27 | 17 | `netSockRecvfromTimeout` | `packages/rt_net/src/sock_core.cj:1228:8` |
| 28 | 17 | `schedLiveSetCJCommandLineArgs` | `packages/rt_sched/sched_live.cj:6125:8` |
| 29 | 17 | `cjw_finalizer_register` | `packages/rt_wasm/wasm_gc.cj:584:8` |
| 30 | 17 | `zCopySlotStream` | `packages/rt_zgc_cycle/src/z_mcc_barriers.cj:779:1` |
| 31 | 17 | `zUpdateDynamicTenuring` | `packages/rt_zgc_cycle/src/z_relocate.cj:516:1` |
| 32 | 16 | `elfVdsoClockGettime` | `packages/rt_loader/src/elf_image.cj:485:8` |
| 33 | 16 | `loaderSlotContainsAddr` | `packages/rt_loader/src/image_registry.cj:403:8` |
| 34 | 16 | `machoContainsRange` | `packages/rt_loader/src/macho_image.cj:458:8` |
| 35 | 16 | `findDirectExtensionData` | `packages/rt_loader/src/type_info.cj:172:1` |
| 36 | 16 | `netSockStrToNetType` | `packages/rt_net/src/sock_core.cj:138:8` |
| 37 | 16 | `netSockSendTimeout` | `packages/rt_net/src/sock_core.cj:731:8` |
| 38 | 16 | `netSockSendtoTimeout` | `packages/rt_net/src/sock_core.cj:1104:8` |
| 39 | 16 | `widthSampleHost` | `packages/rt_sched/width_ctl.cj:844:8` |
| 40 | 16 | `darwinEpollCtlCompat` | `packages/rt_sys/src/platform_darwin.cj:1603:1` |
| 41 | 15 | `dcParsePath` | `packages/rt_eh/src/demangle_decompress.cj:774:1` |
| 42 | 15 | `dmDemangle` | `packages/rt_eh/src/demangler.cj:1074:1` |
| 43 | 15 | `omTypeIsOptionLikeUnassociatedCtor` | `packages/rt_loader/src/reflect_runtime.cj:397:8` |
| 44 | 15 | `loaderGetAssociatedValues` | `packages/rt_loader/src/reflect_runtime.cj:547:8` |
| 45 | 15 | `timEnumInterfacesImpl` | `packages/rt_loader/src/type_info_manager.cj:2343:1` |
| 46 | 15 | `widthMulDiv` | `packages/rt_sched/width_ctl.cj:154:8` |
| 47 | 14 | `rtApiInitRunTypeMap` | `packages/rt_api/src/rt_base_os.cj:424:8` |
| 48 | 14 | `rtApiFormatPrettyOrderInfo` | `packages/rt_api/src/rt_base_os.cj:1361:8` |
| 49 | 14 | `dmDecompress` | `packages/rt_eh/src/demangle_decompress.cj:823:1` |
| 50 | 14 | `tiIsAny` | `packages/rt_loader/src/type_info.cj:270:1` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 119 | `Lexer.CheckUnicodeSecurity` | `packages/lex/src/Lexer.cj:1006:13` |
| 2 | 118 | `ASTKindName` | `packages/ast/src/ASTKind.cj:375:8` |
| 3 | 109 | `PrintState.PrintAstNode` | `packages/ast/src/PrintNode.cj:21:12` |
| 4 | 97 | `Walker.WalkChildrenByKind` | `packages/ast/src/Walker.cj:343:13` |
| 5 | 81 | `LookupCoreIntrinsicKind` | `packages/chir/src/IntrinsicKind.cj:527:8` |
| 6 | 77 | `DemanglerTypeKind.==` | `packages/mangle/src/Demangler.cj:69:12` |
| 7 | 74 | `ArenaConstAnalysis.Evaluate` | `packages/chir/src/opt/ArenaConstAnalysis.cj:486:13` |
| 8 | 73 | `TryEmitMathBitIntrinsic` | `packages/codegen/src/ApplyImpl.cj:48:9` |
| 9 | 72 | `AssignExprReplacement` | `packages/macro/src/MacroUpdateInfo.cj:97:8` |
| 10 | 71 | `Collector.BuildSymbolTable` | `packages/sema/src/Collector.cj:39:12` |
| 11 | 69 | `Collector.AssignDispatchedNode` | `packages/sema/src/Collector.cj:1018:13` |
| 12 | 68 | `ArenaAST2CHIR.FaithfulStdPackageMangle` | `packages/chir/src/translate/ArenaAST2CHIR.cj:4252:13` |
| 13 | 67 | `InitializationChecker.CheckInitialization` | `packages/sema/src/LegalityOfUsage/InitializationChecker.cj:608:13` |
| 14 | 66 | `GenerateIntrinsic` | `packages/codegen/src/IntrinsicsDispatcher.cj:40:9` |
| 15 | 63 | `ArenaClosureConversionPass.TryInlineLambda` | `packages/chir/src/opt/ArenaClosureConversion.cj:1007:13` |
| 16 | 62 | `ASTCloner.copyReferenceExpr` | `packages/ast/src/Clone.cj:2595:13` |
| 17 | 60 | `Parser.ParseDecl` | `packages/parse/src/ParseDecl.cj:370:5` |
| 18 | 59 | `ArenaBytecodeBody.Instruction` | `packages/chir/src/bchir/ChirArena2BCHIR.cj:422:13` |
| 19 | 59 | `ArenaClosureConversionPass.ReconcileABIAll` | `packages/chir/src/opt/ArenaClosureConversion.cj:3554:13` |
| 20 | 58 | `LowerArkTSClasses` | `packages/sema/src/NativeFFI/ArkTS/BeforeBodyTypeCheck/LowerClasses.cj:227:8` |
| 21 | 57 | `ASTCloner.copyImportAndPackage` | `packages/ast/src/Clone.cj:1858:13` |
| 22 | 56 | `ASTCloner.CloneExpr` | `packages/ast/src/Clone.cj:1569:13` |
| 23 | 55 | `ArenaAST2CHIR.BuildArenaPackageWithStats` | `packages/chir/src/translate/ArenaAST2CHIR.cj:952:12` |
| 24 | 53 | `ArenaEscapeGraph.Visit` | `packages/chir/src/opt/ArenaEscapeAnalysis.cj:778:13` |
| 25 | 52 | `AttributeIndex` | `packages/chir/src/Enums.cj:166:8` |
| 26 | 52 | `AttributeName` | `packages/chir/src/Enums.cj:222:8` |
| 27 | 52 | `ArenaClosureConversionPass.ConvertBodyTypesParallel` | `packages/chir/src/opt/ArenaClosureConversion.cj:2837:13` |
| 28 | 51 | `PackageSemaTable.FlushNode` | `packages/ast/src/PackageSemaTable.cj:863:13` |
| 29 | 51 | `IRBuilder2.CreateGEP` | `packages/codegen/src/IRBuilderMemory.cj:715:12` |
| 30 | 51 | `IsPureBitcodeOrArchive` | `packages/driver/src/DriverLLVM.cj:150:10` |
| 31 | 51 | `PerformDesugarAfterTypeCheck` | `packages/sema/src/Desugar/AfterTypeCheck.cj:57:8` |
| 32 | 50 | `WalkExtraBodyChildren` | `packages/ast/src/ASTContext.cj:1468:9` |
| 33 | 50 | `readWasmImportedMemoryLimits` | `packages/driver/src/WasmJsProviderPackager.cj:65:9` |
| 34 | 49 | `ArenaClosureConversionPass.ConvertInstructionsParallel` | `packages/chir/src/opt/ArenaClosureConversion.cj:2535:13` |
| 35 | 49 | `ArenaClosureConversionPass.ConvertBodyTypesFast` | `packages/chir/src/opt/ArenaClosureConversion.cj:2994:13` |
| 36 | 49 | `ArenaConstAnalysis.Visit` | `packages/chir/src/opt/ArenaConstAnalysis.cj:610:13` |
| 37 | 49 | `ArenaFunctionInline.TryInlineInternal` | `packages/chir/src/opt/ArenaFunctionInline.cj:392:13` |
| 38 | 49 | `ArenaRulesChecking.CheckExpression` | `packages/chir/src/opt/ArenaRulesChecking.cj:581:13` |
| 39 | 49 | `SplitCallGraph.Assign` | `packages/codegen/src/CHIRSplitter.cj:1555:5` |
| 40 | 49 | `IRBuilder2.TransformFuncArgs` | `packages/codegen/src/IRBuilderCall.cj:248:13` |
| 41 | 49 | `CjdSemanticType` | `packages/frontend/src/MergeAnnoFromCjd.cj:182:9` |
| 42 | 48 | `ArenaRangeAnalysis.Walk` | `packages/chir/src/opt/ArenaRangeAnalysis.cj:1610:13` |
| 43 | 48 | `ArenaCGTypeInfos.DefineConcrete` | `packages/codegen/src/ArenaCGTypeInfos.cj:187:13` |
| 44 | 48 | `P3ComponentEncoder.SocketsBuiltin` | `packages/driver/src/WasmP3Component.cj:1623:13` |
| 45 | 47 | `GetDiagnoseCategory` | `packages/basic/src/DiagKindRefactor.cj:1079:8` |
| 46 | 47 | `WasmJsExportRecord.init` | `packages/sema/src/NativeFFI/WasmJS/WasmJsExportRecord.cj:193:13` |
| 47 | 47 | `PrepareTyArgsSynthesis` | `packages/sema/src/TypeCheckCall.cj:2832:9` |
| 48 | 46 | `ArenaLocalArrayElementTypes.CollectExactTypes` | `packages/chir/src/opt/ArenaTypeAnalysis.cj:1157:13` |
| 49 | 46 | `Translator.TranslateMemberAccessAsLeftValue` | `packages/chir/src/translate/TranslatorAssignment.cj:526:14` |
| 50 | 45 | `ResolveX86RegSpec` | `packages/sema/src/TypeCheckExpr/InlineAsmExpr.cj:60:9` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 37 | `listToTokens` | `stdlib/libs/std/ast/nodes.cj:1925:9` |
| 2 | 35 | `Array.toTokens` | `stdlib/libs/std/ast/nodes.cj:2008:12` |
| 3 | 33 | `HashMap.addIfAbsentReentrant` | `stdlib/libs/std/collection/hash_map.cj:2106:13` |
| 4 | 33 | `String.replaceString` | `stdlib/libs/std/core/string.cj:1521:13` |
| 5 | 32 | `isValidDeclIdentifierText` | `stdlib/libs/std/ast/common.cj:667:1` |
| 6 | 32 | `printFloatToStdout` | `stdlib/libs/std/core/print.cj:331:1` |
| 7 | 31 | `Array.mergeFromLeft` | `stdlib/libs/std/collection/array_list.cj:2719:13` |
| 8 | 31 | `Array.mergeFromRight` | `stdlib/libs/std/collection/array_list.cj:2862:13` |
| 9 | 30 | `Array.getSequenceLength` | `stdlib/libs/std/collection/array_list.cj:3358:5` |
| 10 | 30 | `HashMap.[]` | `stdlib/libs/std/collection/hash_map.cj:4108:12` |
| 11 | 30 | `Float64.toString` | `stdlib/libs/std/core/to_string.cj:259:12` |
| 12 | 30 | `Float64.toString` | `stdlib/libs/std/core/to_string.cj:356:20` |
| 13 | 29 | `String.split` | `stdlib/libs/std/core/string.cj:1257:20` |
| 14 | 28 | `StringBuilder.append` | `stdlib/libs/std/core/string_builder.cj:559:12` |
| 15 | 28 | `CJ_WasiRealPath` | `stdlib/libs/std/fs/native/wasi_realpath.h:26:21` |
| 16 | 27 | `HashMap.add` | `stdlib/libs/std/collection/hash_map.cj:1828:20` |
| 17 | 27 | `HashMap.addIfAbsent` | `stdlib/libs/std/collection/hash_map.cj:2739:20` |
| 18 | 26 | `FormatSpecifier.fmtInteger` | `stdlib/libs/std/convert/formattable.cj:694:5` |
| 19 | 25 | `createFuncParam` | `stdlib/libs/std/ast/parse_decl.cj:402:1` |
| 20 | 25 | `StringWriter.write` | `stdlib/libs/std/io/string_writer.cj:291:12` |
| 21 | 25 | `Array.getPartition` | `stdlib/libs/std/sort/unstable_sort.cj:150:13` |
| 22 | 24 | `floatComparatorIsDescending` | `stdlib/libs/std/collection/array_list.cj:2413:1` |
| 23 | 24 | `HashMap.replaceReentrant` | `stdlib/libs/std/collection/hash_map.cj:2352:13` |
| 24 | 24 | `pow` | `stdlib/libs/std/math/math_funcs_cjnative.cj:744:8` |
| 25 | 23 | `createConstructor` | `stdlib/libs/std/ast/parse_node.cj:700:1` |
| 26 | 22 | `getOperaterKindOrIdentTokens` | `stdlib/libs/std/ast/common.cj:40:1` |
| 27 | 22 | `skipInterpolationHole` | `stdlib/libs/std/ast/common.cj:210:1` |
| 28 | 22 | `ThisParam.init` | `stdlib/libs/std/ast/decls.cj:1835:12` |
| 29 | 22 | `CJ_CORE_FastPowerDoubleInt64` | `stdlib/libs/std/core/native/math.c:13:15` |
| 30 | 22 | `CJ_CORE_FastPowerFloatInt32` | `stdlib/libs/std/core/native/math.c:50:14` |
| 31 | 22 | `FastStrstr` | `stdlib/libs/std/core/native/string_SIMD.c:287:9` |
| 32 | 22 | `bodyDecl` | `stdlib/libs/std/deriving/resolve/blocks.cj:81:8` |
| 33 | 22 | `countUncRootSegments` | `stdlib/libs/std/fs/utils.cj:357:1` |
| 34 | 22 | `countUncRootSegments` | `stdlib/libs/std/fs/utils.cj:403:1` |
| 35 | 22 | `String.trimInternal` | `stdlib/libs/std/unicode/unicode_extension.cj:3916:13` |
| 36 | 22 | `isFullWidth` | `stdlib/libs/std/unittest/common/unicode.cj:16:9` |
| 37 | 22 | `verifyExhaustiveOrderedIteration` | `stdlib/libs/std/unittest/mock/verify_ordered.cj:71:1` |
| 38 | 21 | `HashMap.containsReentrant` | `stdlib/libs/std/collection/hash_map.cj:3529:13` |
| 39 | 21 | `getRootLen` | `stdlib/libs/std/fs/utils.cj:449:1` |
| 40 | 21 | `getRootLen` | `stdlib/libs/std/fs/utils.cj:506:1` |
| 41 | 21 | `optionLevel` | `stdlib/libs/std/net/native/net_wasip2.c:478:12` |
| 42 | 20 | `TokenKind.opPrecedence` | `stdlib/libs/std/ast/token_kind.cj:1041:5` |
| 43 | 20 | `FormatSpecifier.fmtFloat` | `stdlib/libs/std/convert/formattable.cj:755:5` |
| 44 | 20 | `InitHandle` | `stdlib/libs/std/process/native/process_ffi_win.c:306:13` |
| 45 | 20 | `escapeArgument` | `stdlib/libs/std/process/process.cj:752:1` |
| 46 | 19 | `createMacroExpand` | `stdlib/libs/std/ast/parse_node.cj:386:1` |
| 47 | 19 | `Array.queryGT` | `stdlib/libs/std/collection/array_list.cj:3588:5` |
| 48 | 19 | `Array.queryLT` | `stdlib/libs/std/collection/array_list.cj:3642:5` |
| 49 | 19 | `formatFixedFromUInt64` | `stdlib/libs/std/convert/formattable.cj:1399:9` |
| 50 | 19 | `DeleteTree` | `stdlib/libs/std/fs/native/file_system_win.c:825:17` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 37 | `CHIRSerializerImpl.dispatchExpression` | `src/stdx/chir/serialize.cj:1205:13` |
| 2 | 36 | `KeylessAcEncrypt` | `src/stdx/net/tls/native/provider_asymcipher.c:619:12` |
| 3 | 35 | `DporPopHb.init` | `src/stdx/unittest/concurrent/dpor_pop.cj:145:14` |
| 4 | 34 | `Type.withModal` | `src/stdx/chir/type.cj:871:12` |
| 5 | 33 | `SM4.decrypt` | `src/stdx/crypto/crypto/sm4.cj:594:12` |
| 6 | 32 | `TypeKind.toUInt` | `src/stdx/chir/type.cj:125:14` |
| 7 | 31 | `CHIRDeserializerImpl.configBase` | `src/stdx/chir/deserialize.cj:820:13` |
| 8 | 30 | `Type.isEqualOrSubTypeOf` | `src/stdx/chir/type.cj:528:12` |
| 9 | 29 | `CHIRDeserializerImpl.getExpression` | `src/stdx/chir/deserialize.cj:364:13` |
| 10 | 29 | `BinaryExprKind.toExprKind` | `src/stdx/chir/expression.cj:185:14` |
| 11 | 29 | `tryParseJsonIntFast` | `src/stdx/encoding/json/native.cj:1064:9` |
| 12 | 27 | `CHIRDeserializerImpl.run` | `src/stdx/chir/deserialize.cj:61:5` |
| 13 | 27 | `tryParseJsonIntFast` | `src/stdx/encoding/json/native.cj:487:1` |
| 14 | 27 | `KeylessAcDecrypt` | `src/stdx/net/tls/native/provider_asymcipher.c:381:12` |
| 15 | 27 | `SyntaxNodeImplTranslator.transBinaryOpKind` | `src/stdx/syntax/syntax_node_impl_translator.cj:2237:13` |
| 16 | 25 | `CHIRDeserializerImpl.deserializeExpression` | `src/stdx/chir/deserialize.cj:1459:13` |
| 17 | 25 | `CHIRSerializerImpl.convertToMemoryData` | `src/stdx/chir/serialize.cj:1486:5` |
| 18 | 24 | `BinaryExpr.getOperatorPos` | `src/stdx/syntax/expr.cj:471:12` |
| 19 | 24 | `DporPopDriver.pushSibling` | `src/stdx/unittest/concurrent/dpor_pop.cj:1083:13` |
| 20 | 23 | `collectCaseBindings` | `src/stdx/contract/macros/tokens/tokens.cj:696:1` |
| 21 | 22 | `CHIRDeserializerImpl.getType` | `src/stdx/chir/deserialize.cj:248:13` |
| 22 | 22 | `fake_info_formatter` | `src/stdx/fuzz/native/fake_stacktrace_printer.c:15:6` |
| 23 | 21 | `CHIRDeserializerImpl.getBasicTypeFromBuilder` | `src/stdx/chir/deserialize.cj:182:13` |
| 24 | 21 | `TarEntryType.==` | `src/stdx/compress/tar/tar_entry_type.cj:36:12` |
| 25 | 21 | `HttpEngineConn2.checkAndSetPseudoHeaders` | `src/stdx/net/http/stream_server2_0.cj:815:13` |
| 26 | 21 | `DporPopDriver.pushChild` | `src/stdx/unittest/concurrent/dpor_pop.cj:904:13` |
| 27 | 20 | `Type.isBuiltinType` | `src/stdx/chir/type.cj:388:12` |
| 28 | 20 | `Tar.checkSymbolicLinkTarget` | `src/stdx/compress/tar/tar.cj:188:20` |
| 29 | 20 | `TarEntryType.toString` | `src/stdx/compress/tar/tar_entry_type.cj:61:12` |
| 30 | 20 | `TarEntryType.flag` | `src/stdx/compress/tar/tar_entry_type.cj:85:12` |
| 31 | 20 | `X509Blob.init` | `src/stdx/crypto/x509/der_cert.cj:80:5` |
| 32 | 20 | `multipartBoundary` | `src/stdx/net/http/http_handler.cj:421:1` |
| 33 | 20 | `canonicalPath` | `src/stdx/net/http/utils.cj:94:1` |
| 34 | 20 | `SyntaxNodeImplCreator.createAtomicTypeImpl` | `src/stdx/syntax/syntax_node_impl_creator.cj:2551:12` |
| 35 | 20 | `SyntaxNodeImplTranslator.transAtomicType` | `src/stdx/syntax/syntax_node_impl_translator.cj:3493:13` |
| 36 | 19 | `parseIPv6` | `src/stdx/encoding/url/url_util.cj:559:1` |
| 37 | 19 | `FlatbufferNodeTranslator.getPrimitiveTypeKind` | `src/stdx/syntax/parser_impl.cj:749:13` |
| 38 | 19 | `SyntaxNodeImplTranslator.transAssignOpKind` | `src/stdx/syntax/syntax_node_impl_translator.cj:2189:13` |
| 39 | 18 | `MacroError.toString` | `src/stdx/actors/macros/macro_errors.cj:39:21` |
| 40 | 18 | `gateBlock` | `src/stdx/contract/macros/validation/type.cj:836:1` |
| 41 | 18 | `ClientStream.writeHeaders` | `src/stdx/net/http/stream_client.cj:561:13` |
| 42 | 18 | `Http2ClientEngineConn.readBody` | `src/stdx/net/http/stream_client.cj:1275:5` |
| 43 | 18 | `FlatbufferNodeTranslator.transFuncBody` | `src/stdx/syntax/parser_impl.cj:2800:5` |
| 44 | 18 | `FlatbufferNodeTranslator.transLitConst` | `src/stdx/syntax/parser_impl.cj:4730:13` |
| 45 | 18 | `SyntaxNodeImplTranslator.transStringLitConstExpr` | `src/stdx/syntax/syntax_node_impl_translator.cj:1938:13` |
| 46 | 17 | `CHIRDeserializerImpl.getValue` | `src/stdx/chir/deserialize.cj:696:13` |
| 47 | 17 | `Tar.extract` | `src/stdx/compress/tar/tar.cj:105:19` |
| 48 | 17 | `injectCtorInvariantsInTry` | `src/stdx/contract/macros/generate/constructor.cj:855:1` |
| 49 | 17 | `validateGhostToken` | `src/stdx/contract/macros/validation/type.cj:365:1` |
| 50 | 17 | `parseHeader` | `src/stdx/crypto/common/pem_parser.cj:130:1` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 75 | `tokenizeCangjieSource` | `packages/cjpm/src/implement/map.cj:148:9` |
| 2 | 37 | `MinimumScopeCheck.collect` | `packages/cjlint/src/ScopeRules.cj:21:5` |
| 3 | 37 | `SemanticDocument.recoverCompletion` | `packages/lsp/src/Semantics.cj:235:13` |
| 4 | 36 | `ProjectCommand.semanticArguments` | `packages/lsp/server/src/Project.cj:84:5` |
| 5 | 35 | `SemanticDocument.init` | `packages/lsp/src/Semantics.cj:127:12` |
| 6 | 33 | `SpawnMutexCheck.visitBlock` | `packages/cjlint/src/SpawnMutexRules.cj:127:13` |
| 7 | 32 | `RecordSession.run` | `packages/cjprof/src/record.cj:134:5` |
| 8 | 32 | `TypeParser.parseType` | `packages/hle/src/tool/type_parser.cj:187:5` |
| 9 | 31 | `checkPathFunction` | `packages/cjlint/src/PathValidationRules.cj:20:1` |
| 10 | 31 | `createPackageCompileTasks.createForTarget` | `packages/cjpm/src/implement/build_parallel.cj:1453:5` |
| 11 | 31 | `isPathIncluded` | `packages/cjpm/src/implement/bundle.cj:370:1` |
| 12 | 30 | `ProfileCache.load` | `packages/cjprof/src/cache.cj:103:12` |
| 13 | 30 | `HttpView.route` | `packages/cjprof/src/http.cj:219:5` |
| 14 | 30 | `GlobalConfig.collectRequiredUnionMemberCounts` | `packages/hle/src/tool/global_config.cj:176:12` |
| 15 | 30 | `RenameTransaction.init` | `packages/lsp/server/src/Rename.cj:41:5` |
| 16 | 29 | `TsType.toString` | `packages/hle/src/tool/ts_type.cj:62:12` |
| 17 | 28 | `publicHardcodedIp` | `packages/cjlint/src/AddressRules.cj:9:1` |
| 18 | 27 | `ElfImage.init` | `packages/cjprof/src/elf.cj:42:5` |
| 19 | 27 | `toCJType` | `packages/hle/src/tool/type_conversion.cj:66:9` |
| 20 | 27 | `ProjectGraph.init` | `packages/lsp/server/src/Project.cj:164:5` |
| 21 | 26 | `handleCompilerFlags` | `packages/cjpm/src/command/compiler_flags.cj:35:1` |
| 22 | 26 | `deserializePackage` | `packages/cjpm/src/config/package.cj:102:1` |
| 23 | 26 | `stripDecimalLeadingZeros` | `packages/hle/src/tool/common.cj:326:9` |
| 24 | 25 | `ImmutableCheck.scan` | `packages/cjlint/src/ImmutableRules.cj:196:5` |
| 25 | 25 | `LockOrderCheck.finish` | `packages/cjlint/src/LockOrderRules.cj:139:5` |
| 26 | 25 | `compilerFlagsForTarget` | `packages/cjpm/src/implement/build.cj:1046:1` |
| 27 | 25 | `ITEMTYPE.toString` | `packages/cjpm/src/toml/lex_item.cj:64:12` |
| 28 | 25 | `main` | `packages/hle/src/main.cj:100:1` |
| 29 | 25 | `parseFile` | `packages/hle/src/main.cj:421:1` |
| 30 | 25 | `main` | `packages/lsp/server/src/main.cj:860:1` |
| 31 | 24 | `LogInputCheck.payload` | `packages/cjlint/src/LogInputRules.cj:73:5` |
| 32 | 24 | `ShortCircuitCheck.operand` | `packages/cjlint/src/ShortCircuitRules.cj:58:5` |
| 33 | 24 | `GlobalConfig.scanTypeForAnonymousInterface` | `packages/hle/src/tool/global_config.cj:382:13` |
| 34 | 23 | `LogInputCheck.run` | `packages/cjlint/src/LogInputRules.cj:163:5` |
| 35 | 23 | `restrictedSyntaxName` | `packages/cjlint/src/RestrictedSyntaxRules.cj:8:1` |
| 36 | 23 | `checkDeserialization` | `packages/cjlint/src/SerializationRules.cj:152:1` |
| 37 | 23 | `ShortCircuitCheck.functionEffect` | `packages/cjlint/src/ShortCircuitRules.cj:10:5` |
| 38 | 23 | `splitOptionTokens` | `packages/cjpm/src/implement/build.cj:624:9` |
| 39 | 23 | `mkUnittestArgs` | `packages/cjpm/src/implement/test.cj:804:1` |
| 40 | 23 | `LexStateMachine.lexValue` | `packages/cjpm/src/toml/lex_state.cj:358:12` |
| 41 | 23 | `parseCli` | `packages/cjprof/src/cli.cj:26:1` |
| 42 | 23 | `CompletionRequest.result` | `packages/lsp/server/src/Completion.cj:134:5` |
| 43 | 22 | `constructSourceLocations` | `packages/cjpm/src/config/cjmp.cj:1117:9` |
| 44 | 22 | `verifyNativeExeAndDynamicCheckContentsAndCorruptionRebuild` | `packages/cjpm/src/implement/build_parallel.cj:2309:1` |
| 45 | 22 | `Parser.value` | `packages/cjpm/src/toml/parser.cj:214:5` |
| 46 | 22 | `Parser.addContext` | `packages/cjpm/src/toml/parser.cj:481:5` |
| 47 | 22 | `HttpView.buildTypes` | `packages/cjprof/src/http.cj:108:5` |
| 48 | 22 | `SemanticDocument.Hover` | `packages/lsp/src/Semantics.cj:701:12` |
| 49 | 21 | `TestAnnotationScanner.scan` | `packages/cjcov/src/core/parsecov.cj:353:5` |
| 50 | 21 | `RegexPayloadCheck.text` | `packages/cjlint/src/RegexRules.cj:42:5` |
