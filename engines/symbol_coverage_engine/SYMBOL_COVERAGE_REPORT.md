# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 142 | 4,840 | 399 | 3 | 4,438 | 0 | 91.69% | 13,434 | 2 |
| cjcj | 24 | 802 | 25,186 | 1,508 | 8 | 23,655 | 15 | 93.98% | 94,380 | 114 |
| cangjie-runtime | 49 | 568 | 14,084 | 1,169 | 61 | 12,669 | 185 | 91.27% | 24,186 | 121 |
| cangjie-stdx | 48 | 358 | 8,843 | 1,570 | 37 | 6,904 | 332 | 81.83% | 19,520 | 1,388 |
| cjcj-tools | 10 | 241 | 3,340 | 200 | 7 | 3,133 | 0 | 93.80% | 15,072 | 6 |
| **合计** | 145 | 2,111 | 56,293 | 4,846 | 116 | 50,799 | 532 | 91.19% | 166,592 | 1,631 |

仅统计有函数体的实现时，共 53,345 个，其中 L0 2,118 个、L1 36 个、L2 50,659 个、L3 532 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 221 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。172 个套件有可定位的正向验证与负对照记录。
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
| 1 | 1 | `cjTrap` | `packages/rt_asm/src/rt_asm.cj:370:8` |
| 2 | 1 | `cjTrap` | `packages/rt_asm/src/rt_asm.cj:376:8` |
| 3 | 0 | `ApplyCangjieMethodStub` | `packages/rt_api/src/rt_apply.cj:36:9` |
| 4 | 0 | `ApplyCangjieMethodStubFloat32` | `packages/rt_api/src/rt_apply.cj:39:9` |
| 5 | 0 | `ApplyCangjieMethodStubFloat64` | `packages/rt_api/src/rt_apply.cj:42:9` |
| 6 | 0 | `CJ_MCC_ThrowException` | `packages/rt_api/src/rt_apply.cj:45:9` |
| 7 | 0 | `liveBytePtr` | `packages/rt_api/src/rt_base_os.cj:123:1` |
| 8 | 0 | `pthread_create` | `packages/rt_api/src/rt_carrier.cj:40:9` |
| 9 | 0 | `pthread_join` | `packages/rt_api/src/rt_carrier.cj:43:9` |
| 10 | 0 | `pthread_self` | `packages/rt_api/src/rt_carrier.cj:46:9` |
| 11 | 0 | `ExecuteCangjieStub` | `packages/rt_api/src/rt_carrier.cj:49:9` |
| 12 | 0 | `pthread_key_delete` | `packages/rt_api/src/rt_carrier.cj:60:9` |
| 13 | 0 | `pthread_key_create` | `packages/rt_api/src/rt_carrier.cj:63:9` |
| 14 | 0 | `pthread_setspecific` | `packages/rt_api/src/rt_carrier.cj:66:9` |
| 15 | 0 | `pthread_getspecific` | `packages/rt_api/src/rt_carrier.cj:69:9` |
| 16 | 0 | `cj_tls_set_carrier` | `packages/rt_api/src/rt_carrier.cj:133:9` |
| 17 | 0 | `pthread_getattr_np` | `packages/rt_api/src/rt_carrier.cj:364:5` |
| 18 | 0 | `pthread_attr_getstack` | `packages/rt_api/src/rt_carrier.cj:366:5` |
| 19 | 0 | `pthread_attr_destroy` | `packages/rt_api/src/rt_carrier.cj:368:5` |
| 20 | 0 | `pthread_get_stackaddr_np` | `packages/rt_api/src/rt_carrier.cj:392:5` |
| 21 | 0 | `pthread_get_stacksize_np` | `packages/rt_api/src/rt_carrier.cj:394:5` |
| 22 | 0 | `GetCurrentThreadStackLimits` | `packages/rt_api/src/rt_carrier.cj:416:5` |
| 23 | 0 | `rtCarrierStackBounds` | `packages/rt_api/src/rt_carrier.cj:436:1` |
| 24 | 0 | `exit` | `packages/rt_api/src/rt_entrypoints.cj:911:9` |
| 25 | 0 | `getenv` | `packages/rt_api/src/rt_entrypoints.cj:1003:9` |
| 26 | 0 | `cj_api_hook_call` | `packages/rt_api/src/rt_live_api.cj:56:9` |
| 27 | 0 | `ctrlBytePtr` | `packages/rt_api/src/rt_runtime_state.cj:177:1` |
| 28 | 0 | `calloc` | `packages/rt_api/src/rt_trace.cj:56:9` |
| 29 | 0 | `free` | `packages/rt_api/src/rt_trace.cj:58:9` |
| 30 | 0 | `rtRestoreUiStack` | `packages/rt_api/src/rt_transition.cj:233:1` |
| 31 | 0 | `cj_sys_syscall6` | `packages/rt_asm/src/rt_asm.cj:134:9` |
| 32 | 0 | `cj_ctx_init` | `packages/rt_asm/src/rt_asm.cj:145:9` |
| 33 | 0 | `cj_ctx_swap` | `packages/rt_asm/src/rt_asm.cj:153:9` |
| 34 | 0 | `cj_stack_pivot_call` | `packages/rt_asm/src/rt_asm.cj:158:9` |
| 35 | 0 | `cj_sync_set_hooks` | `packages/rt_asm/src/rt_asm.cj:166:9` |
| 36 | 0 | `cj_sync_hook_call` | `packages/rt_asm/src/rt_asm.cj:169:9` |
| 37 | 0 | `cj_set_safepoint_handler` | `packages/rt_asm/src/rt_asm.cj:177:9` |
| 38 | 0 | `cj_safepoint_poll_trampoline` | `packages/rt_asm/src/rt_asm.cj:181:9` |
| 39 | 0 | `cj_read_sp` | `packages/rt_asm/src/rt_asm.cj:184:9` |
| 40 | 0 | `cj_read_fp` | `packages/rt_asm/src/rt_asm.cj:188:9` |
| 41 | 0 | `cj_tls_base` | `packages/rt_asm/src/rt_asm.cj:191:9` |
| 42 | 0 | `cj_get_managed_tls` | `packages/rt_asm/src/rt_asm.cj:194:9` |
| 43 | 0 | `cj_cpu_pause` | `packages/rt_asm/src/rt_asm.cj:197:9` |
| 44 | 0 | `cj_cpu_ticks` | `packages/rt_asm/src/rt_asm.cj:200:9` |
| 45 | 0 | `cj_rt_root_slot` | `packages/rt_asm/src/rt_asm.cj:203:9` |
| 46 | 0 | `cj_atomic_load_u32` | `packages/rt_asm/src/rt_asm.cj:207:9` |
| 47 | 0 | `cj_atomic_store_u32` | `packages/rt_asm/src/rt_asm.cj:209:9` |
| 48 | 0 | `cj_atomic_cas_u32` | `packages/rt_asm/src/rt_asm.cj:211:9` |
| 49 | 0 | `cj_atomic_xchg_u32` | `packages/rt_asm/src/rt_asm.cj:213:9` |
| 50 | 0 | `cj_atomic_fetch_add_u32` | `packages/rt_asm/src/rt_asm.cj:215:9` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 26 | `CheckBinaryExprCaseBuiltIn` | `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:1349:10` |
| 2 | 17 | `SynFlowExpr` | `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:358:9` |
| 3 | 16 | `MacroCallDiagInfo.MapPos` | `packages/basic/src/MacroCallDiagInfo.cj:173:12` |
| 4 | 15 | `IsCangjieIdentifier` | `packages/utils/src/Unicode.cj:398:8` |
| 5 | 8 | `Node.GetMacroCallNewPos` | `packages/ast/src/Node.cj:610:12` |
| 6 | 4 | `Parser.PopulateMacroOriginPositions` | `packages/parse/src/ParseMacro.cj:491:13` |
| 7 | 4 | `IsASCIIIdStart` | `packages/utils/src/Unicode.cj:372:8` |
| 8 | 2 | `ReplaceSplitCache` | `packages/codegen/src/CHIRSplitter.cj:55:16` |
| 9 | 2 | `WaitForAnyThreadFuture` | `packages/driver/src/ToolFuture.cj:494:9` |
| 10 | 2 | `AtomicReplaceFile` | `packages/incremental_compilation/src/CGUObjectCache.cj:31:16` |
| 11 | 2 | `TypeChecker.SynthesizeAndReplaceIdealTy` | `packages/sema/src/TypeCheckExpr/Block.cj:7:12` |
| 12 | 2 | `TypeChecker.SynthesizeAndReplaceIdealTy` | `packages/sema/src/TypeCheckExpr/Block.cj:123:14` |
| 13 | 2 | `canRemovePath` | `packages/utils/src/FileUtil.cj:373:9` |
| 14 | 1 | `DiagnosticHandler.EmitCategoryDiagnosticInfos` | `packages/basic/src/DiagnosticEngine.cj:415:17` |
| 15 | 1 | `DiagnosticHandler.GetCategoryDiagnostic` | `packages/basic/src/DiagnosticEngine.cj:428:17` |
| 16 | 1 | `ChirFuncArena.hasProvisionalIds` | `packages/chir/src/ChirFuncArena.cj:256:16` |
| 17 | 1 | `GenNameForBB` | `packages/codegen/src/CGUtils.cj:60:8` |
| 18 | 1 | `HasClosedInterfaceTables` | `packages/codegen/src/LLVMBitcode.cj:34:8` |
| 19 | 1 | `RemoveMembersShouldNotInherit` | `packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj:177:9` |
| 20 | 1 | `RemoveInvisibleMember` | `packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj:181:9` |
| 21 | 1 | `StructInheritanceChecker.RemoveAbstractMembers` | `packages/sema/src/InheritanceChecker/StructInheritanceChecker.cj:1164:13` |
| 22 | 1 | `SynBinaryOperand` | `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:232:9` |
| 23 | 1 | `ChkBinaryOperand` | `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:240:9` |
| 24 | 1 | `SynFlowExpr` | `packages/sema/src/TypeCheckExpr/BinaryExpr.cj:934:9` |
| 25 | 1 | `IsASCIIIdContinue` | `packages/utils/src/Unicode.cj:378:8` |
| 26 | 0 | `InvertedIndex.init` | `packages/ast/src/ASTContext.cj:35:12` |
| 27 | 0 | `InvertedIndex.GetScopeGate` | `packages/ast/src/ASTContext.cj:81:12` |
| 28 | 0 | `InvertedIndex.SortedKindIndices` | `packages/ast/src/ASTContext.cj:136:20` |
| 29 | 0 | `Names.init` | `packages/ast/src/ASTContext.cj:320:12` |
| 30 | 0 | `Candidate.init` | `packages/ast/src/ASTContext.cj:347:12` |
| 31 | 0 | `ASTContext.ClearTypeCheckCache` | `packages/ast/src/ASTContext.cj:937:12` |
| 32 | 0 | `ASTTypeValidator.init` | `packages/ast/src/ASTTypeValidator.cj:16:12` |
| 33 | 0 | `ASTAttributeBits.init` | `packages/ast/src/AttributePack.cj:367:5` |
| 34 | 0 | `AttributePack.init` | `packages/ast/src/AttributePack.cj:410:12` |
| 35 | 0 | `BodyWalkerScratch.init` | `packages/ast/src/BodyTypeckResults.cj:68:12` |
| 36 | 0 | `BodyEdit.Apply` | `packages/ast/src/BodyTypeckResults.cj:214:12` |
| 37 | 0 | `BodyField.init` | `packages/ast/src/BodyTypeckResults.cj:242:5` |
| 38 | 0 | `TargetCache.init` | `packages/ast/src/Cache.cj:10:12` |
| 39 | 0 | `CacheKey.init` | `packages/ast/src/Cache.cj:39:12` |
| 40 | 0 | `TypeCheckCache.init` | `packages/ast/src/Cache.cj:73:12` |
| 41 | 0 | `MemSig.init` | `packages/ast/src/Cache.cj:133:12` |
| 42 | 0 | `DefaultVisitFunc` | `packages/ast/src/Clone.cj:6:8` |
| 43 | 0 | `ASTCloner.init` | `packages/ast/src/Clone.cj:129:12` |
| 44 | 0 | `Comment.init` | `packages/ast/src/Comment.cj:22:12` |
| 45 | 0 | `CommentGroup.init` | `packages/ast/src/Comment.cj:48:12` |
| 46 | 0 | `CommentGroups.init` | `packages/ast/src/Comment.cj:74:12` |
| 47 | 0 | `DeclHash.init` | `packages/ast/src/DeclNodes.cj:15:12` |
| 48 | 0 | `FloatLiteralValue.init` | `packages/ast/src/ExprNodes.cj:234:12` |
| 49 | 0 | `ConstNumValue.init` | `packages/ast/src/ExprNodes.cj:241:12` |
| 50 | 0 | `Handler.init` | `packages/ast/src/ExprNodes.cj:539:12` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 11 | `fail` | `stdlib/libs/std/net/native/net_wasip2.c:42:12` |
| 2 | 11 | `fail` | `stdlib/libs/std/net/native/net_wasip3.c:184:12` |
| 3 | 9 | `CJ_OS_IsTypeFunc` | `stdlib/libs/std/posix/native/file_dirc.c:62:13` |
| 4 | 8 | `GetCurrentWorkingDirectory` | `stdlib/libs/std/process/native/process_impl_macos.c:457:7` |
| 5 | 7 | `CJ_SOCKET_GetErrMessage` | `stdlib/libs/std/net/native/net_wasip2.c:65:7` |
| 6 | 7 | `CJ_SOCKET_GetErrMessage` | `stdlib/libs/std/net/native/net_wasip3.c:207:7` |
| 7 | 5 | `CJ_AST_ParseReceiverDecl` | `stdlib/libs/std/ast/native/ast_api.cpp:552:11` |
| 8 | 5 | `GetDesiredAccess` | `stdlib/libs/std/fs/native/file_system_win.c:1091:14` |
| 9 | 5 | `sameAddr` | `stdlib/libs/std/net/native/net_wasip3.c:310:13` |
| 10 | 5 | `GetSystemTimeOrUserTime` | `stdlib/libs/std/process/native/process_impl_macos.c:48:9` |
| 11 | 4 | `CJ_OS_GetStdHandle` | `stdlib/libs/std/process/native/process_ffi_win.c:1119:17` |
| 12 | 4 | `CJ_OS_GetProcessInfoByPid` | `stdlib/libs/std/process/native/process_impl_macos.c:527:21` |
| 13 | 3 | `Chmod` | `stdlib/libs/std/fs/native/file_system.h:94:15` |
| 14 | 3 | `wasiFamily` | `stdlib/libs/std/net/native/net_wasip2.c:78:12` |
| 15 | 3 | `StartInfoStd` | `stdlib/libs/std/process/native/process_ffi_win.c:294:15` |
| 16 | 2 | `CJ_CORE_CanUseSIMD` | `stdlib/libs/std/core/native/SIMD_support.c:14:6` |
| 17 | 2 | `CJ_CORE_PrintUTF8` | `stdlib/libs/std/core/native/print.c:80:16` |
| 18 | 2 | `CJ_CORE_ErrorPrintUTF8` | `stdlib/libs/std/core/native/print.c:101:16` |
| 19 | 2 | `IsDirectory` | `stdlib/libs/std/fs/native/file_system_win.c:129:15` |
| 20 | 2 | `checkedFd` | `stdlib/libs/std/net/native/net_wasip2.c:141:12` |
| 21 | 2 | `toFamily` | `stdlib/libs/std/net/native/net_wasip3.c:239:12` |
| 22 | 2 | `CJ_OS_ProcessorCount` | `stdlib/libs/std/runtime/native/runtime_ffi.c:24:16` |
| 23 | 1 | `GetDefaultFsResult` | `stdlib/libs/std/fs/native/file_system.h:129:16` |
| 24 | 1 | `CJ_FS_Exists` | `stdlib/libs/std/fs/native/file_system_win.c:414:15` |
| 25 | 1 | `CJ_FS_CloseFile` | `stdlib/libs/std/fs/native/file_system_win.c:1179:16` |
| 26 | 1 | `CJ_GetOptionInt` | `stdlib/libs/std/net/native/net_wasip2.c:559:5` |
| 27 | 1 | `CJ_RawAddressLenGet` | `stdlib/libs/std/net/native/net_wasip2.c:600:10` |
| 28 | 1 | `check` | `stdlib/libs/std/net/native/net_wasip3.c:234:12` |
| 29 | 1 | `runWait` | `stdlib/libs/std/net/native/net_wasip3.c:408:13` |
| 30 | 1 | `awaitCall` | `stdlib/libs/std/net/native/net_wasip3.c:436:17` |
| 31 | 1 | `cancelled` | `stdlib/libs/std/net/native/net_wasip3.c:442:12` |
| 32 | 1 | `clamp` | `stdlib/libs/std/net/native/net_wasip3.c:477:17` |
| 33 | 1 | `CJ_GetOptionInt` | `stdlib/libs/std/net/native/net_wasip3.c:1144:5` |
| 34 | 1 | `CJ_RawAddressLenGet` | `stdlib/libs/std/net/native/net_wasip3.c:1185:10` |
| 35 | 1 | `EnterBlockingSyscall` | `stdlib/libs/std/process/native/process_ffi_unix.c:74:13` |
| 36 | 1 | `EnterBlockingSyscall` | `stdlib/libs/std/process/native/process_ffi_win.c:54:13` |
| 37 | 1 | `CJ_OS_CloseFile` | `stdlib/libs/std/process/native/process_ffi_win.c:1086:16` |
| 38 | 1 | `CJ_TIME_Now` | `stdlib/libs/std/time/native/time.c:18:20` |
| 39 | 1 | `CJ_TIME_MonotonicNow` | `stdlib/libs/std/time/native/time.c:35:20` |
| 40 | 0 | `CJ_AST_ParseExpr` | `stdlib/libs/std/ast/ffi.cj:19:5` |
| 41 | 0 | `CJ_AST_ParseDecl` | `stdlib/libs/std/ast/ffi.cj:21:5` |
| 42 | 0 | `CJ_AST_ParseReceiverDecl` | `stdlib/libs/std/ast/ffi.cj:23:5` |
| 43 | 0 | `CJ_AST_ParsePropMemberDecl` | `stdlib/libs/std/ast/ffi.cj:25:5` |
| 44 | 0 | `CJ_AST_ParsePrimaryConstructor` | `stdlib/libs/std/ast/ffi.cj:27:5` |
| 45 | 0 | `CJ_AST_ParsePattern` | `stdlib/libs/std/ast/ffi.cj:29:5` |
| 46 | 0 | `CJ_AST_ParseType` | `stdlib/libs/std/ast/ffi.cj:31:5` |
| 47 | 0 | `CJ_AST_ParseTopLevel` | `stdlib/libs/std/ast/ffi.cj:33:5` |
| 48 | 0 | `CJ_AST_ParseAnnotationArguments` | `stdlib/libs/std/ast/ffi.cj:35:5` |
| 49 | 0 | `CJ_AST_Lex` | `stdlib/libs/std/ast/ffi.cj:37:5` |
| 50 | 0 | `CJ_CheckParentContext` | `stdlib/libs/std/ast/ffi.cj:39:5` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 16 | `SM4.encrypt` | `src/stdx/crypto/crypto/sm4.cj:507:12` |
| 2 | 16 | `ContextKey.configure` | `src/stdx/net/tls/context_cache.cj:83:5` |
| 3 | 16 | `SignatureSchemeType.==` | `src/stdx/net/tls/tls_signature.cj:93:12` |
| 4 | 16 | `SeeingPrimitiveTypeAndDot` | `src/stdx/syntax/native/ParserSyntaxImpl.h:101:10` |
| 5 | 15 | `TlsContext.decryptCallbackWrapper` | `src/stdx/net/tls/handshake.cj:99:13` |
| 6 | 15 | `SignatureSchemeType.toString` | `src/stdx/net/tls/tls_signature.cj:74:12` |
| 7 | 15 | `ParserSyntaxImpl.Peek` | `src/stdx/syntax/native/ParserSyntaxImpl.cpp:40:14` |
| 8 | 14 | `parseAndCheckSignatureAlgorithm` | `src/stdx/crypto/x509/der_cert.cj:203:1` |
| 9 | 14 | `SignatureAlgorithm.toString` | `src/stdx/crypto/x509/signature.cj:66:21` |
| 10 | 13 | `KeylessGetEcParams` | `src/stdx/net/tls/native/provider_keymgt.c:442:13` |
| 11 | 13 | `SeeingPrimitiveTypeAndLParen` | `src/stdx/syntax/native/ParserSyntaxImpl.h:91:10` |
| 12 | 12 | `TlsContext.signCallbackWrapper` | `src/stdx/net/tls/handshake.cj:62:13` |
| 13 | 12 | `Mgf1` | `src/stdx/net/tls/native/provider_signature.c:144:12` |
| 14 | 11 | `KeylessRsaSign` | `src/stdx/net/tls/native/provider_signature.c:962:12` |
| 15 | 10 | `SM4.decrypt` | `src/stdx/crypto/crypto/sm4.cj:364:12` |
| 16 | 10 | `KeylessImportRsa` | `src/stdx/net/tls/native/provider_keymgt.c:103:12` |
| 17 | 9 | `getHashName` | `src/stdx/crypto/digest/hmac.cj:75:1` |
| 18 | 9 | `Curve.getNum` | `src/stdx/crypto/keys/ecdsa.cj:18:5` |
| 19 | 9 | `GeneralPrivateKey.decodeFromPem` | `src/stdx/crypto/keys/keys.cj:245:22` |
| 20 | 9 | `getDigest` | `src/stdx/crypto/keys/rsa.cj:451:1` |
| 21 | 9 | `encryptOAEP` | `src/stdx/crypto/keys/rsa.cj:620:8` |
| 22 | 9 | `encryptSM2` | `src/stdx/crypto/keys/sm2.cj:271:1` |
| 23 | 9 | `decryptSM2` | `src/stdx/crypto/keys/sm2.cj:319:1` |
| 24 | 9 | `X509Name.toString` | `src/stdx/crypto/x509/certificate.cj:503:21` |
| 25 | 9 | `DerField.asTime` | `src/stdx/crypto/x509/der.cj:41:5` |
| 26 | 9 | `DigestLenFor` | `src/stdx/net/tls/native/provider_signature.c:744:15` |
| 27 | 9 | `BuildRemoteAlg` | `src/stdx/net/tls/native/provider_signature.c:781:12` |
| 28 | 8 | `signWithPadding` | `src/stdx/crypto/keys/rsa.cj:465:1` |
| 29 | 8 | `decryptOAEP` | `src/stdx/crypto/keys/rsa.cj:719:8` |
| 30 | 8 | `X509Certificate.init` | `src/stdx/crypto/x509/certificate.cj:30:12` |
| 31 | 8 | `SignatureAlgorithm.getDigest` | `src/stdx/crypto/x509/signature.cj:86:5` |
| 32 | 8 | `ContextKey.init` | `src/stdx/net/tls/context_cache.cj:32:5` |
| 33 | 8 | `KeylessPssPrepareBuffers` | `src/stdx/net/tls/native/provider_signature.c:211:12` |
| 34 | 8 | `ResolveMd` | `src/stdx/net/tls/native/provider_signature.c:529:22` |
| 35 | 8 | `TlsRawSocket.tryHandshake` | `src/stdx/net/tls/stream.cj:408:13` |
| 36 | 7 | `generateRSA` | `src/stdx/crypto/keys/rsa.cj:273:8` |
| 37 | 7 | `encryptPKCS1` | `src/stdx/crypto/keys/rsa.cj:581:8` |
| 38 | 7 | `TlsContext.configureVerifyMode` | `src/stdx/net/tls/handshake.cj:273:13` |
| 39 | 7 | `DefaultDigestForKey` | `src/stdx/net/tls/native/provider_keymgt.c:375:20` |
| 40 | 7 | `KeylessPssComputeDigest` | `src/stdx/net/tls/native/provider_signature.c:236:12` |
| 41 | 7 | `TlsRawSocket.fill` | `src/stdx/net/tls/stream.cj:483:13` |
| 42 | 7 | `TlsClientConfig.certificate` | `src/stdx/net/tls/tls_client_config.cj:141:16` |
| 43 | 7 | `TokenWriter.GetTokenLength` | `src/stdx/syntax/native/TokenWriter.h:31:15` |
| 44 | 6 | `GeneralPrivateKey.decryptImpl` | `src/stdx/crypto/keys/keys.cj:288:27` |
| 45 | 6 | `verifyWithPadding` | `src/stdx/crypto/keys/rsa.cj:523:1` |
| 46 | 6 | `decryptPKCS1` | `src/stdx/crypto/keys/rsa.cj:683:8` |
| 47 | 6 | `generateSM2Key` | `src/stdx/crypto/keys/sm2.cj:184:8` |
| 48 | 6 | `X509CsrBlob.init` | `src/stdx/crypto/x509/csr_blob.cj:36:5` |
| 49 | 6 | `X500Principal.toString` | `src/stdx/crypto/x509/der_principal.cj:37:21` |
| 50 | 6 | `DerClass.==` | `src/stdx/crypto/x509/der_type.cj:62:21` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 6 | `Rebuilder.init` | `packages/cjpm/src/implement/build_parallel.cj:1773:5` |
| 2 | 0 | `Options.init` | `packages/cjcompat/src/Options.cj:17:5` |
| 3 | 0 | `FileJson.init` | `packages/cjcov/src/core/json.cj:17:12` |
| 4 | 0 | `openat` | `packages/cjfmt/src/Directory.cj:58:5` |
| 5 | 0 | `mkdirat` | `packages/cjfmt/src/Directory.cj:59:5` |
| 6 | 0 | `close` | `packages/cjfmt/src/Directory.cj:60:5` |
| 7 | 0 | `statx` | `packages/cjfmt/src/Directory.cj:61:5` |
| 8 | 0 | `pread` | `packages/cjfmt/src/Directory.cj:62:5` |
| 9 | 0 | `pwrite` | `packages/cjfmt/src/Directory.cj:63:5` |
| 10 | 0 | `ftruncate` | `packages/cjfmt/src/Directory.cj:64:5` |
| 11 | 0 | `GetFileInformationByHandle` | `packages/cjfmt/src/Directory.cj:201:5` |
| 12 | 0 | `fstat` | `packages/cjfmt/src/Directory.cj:219:5` |
| 13 | 0 | `FormatDirectory.close` | `packages/cjfmt/src/Directory.cj:275:12` |
| 14 | 0 | `ScriptArgs.init` | `packages/cjpm/src/command/build_script.cj:16:5` |
| 15 | 0 | `Handle.printHelp` | `packages/cjpm/src/command/cjpm.cj:108:17` |
| 16 | 0 | `CpmCommand.printPass` | `packages/cjpm/src/command/cjpm.cj:145:21` |
| 17 | 0 | `MapCommand.printPass` | `packages/cjpm/src/command/map.cj:63:21` |
| 18 | 0 | `ShowCommand.printPass` | `packages/cjpm/src/command/show.cj:41:21` |
| 19 | 0 | `RepositoryInfo.init` | `packages/cjpm/src/config/central_repository.cj:23:12` |
| 20 | 0 | `FullName.init` | `packages/cjpm/src/config/cjc_dependency.cj:36:13` |
| 21 | 0 | `RequiresPackagesInfo.init` | `packages/cjpm/src/config/cjc_dependency.cj:144:12` |
| 22 | 0 | `Feature.init` | `packages/cjpm/src/config/cjmp.cj:32:13` |
| 23 | 0 | `FeatureMappingBuilder.init` | `packages/cjpm/src/config/cjmp.cj:93:5` |
| 24 | 0 | `FeatureMapping.init` | `packages/cjpm/src/config/cjmp.cj:111:31` |
| 25 | 0 | `CJMPPackageInfo.init` | `packages/cjpm/src/config/cjmp.cj:236:12` |
| 26 | 0 | `Node.init` | `packages/cjpm/src/config/cjmp.cj:416:5` |
| 27 | 0 | `Location.init` | `packages/cjpm/src/config/cjmp.cj:435:5` |
| 28 | 0 | `ParseContext.init` | `packages/cjpm/src/config/cjmp.cj:452:5` |
| 29 | 0 | `ConfigObject.isOptional` | `packages/cjpm/src/config/cjmp.cj:498:12` |
| 30 | 0 | `ConfigObject.typename` | `packages/cjpm/src/config/cjmp.cj:499:12` |
| 31 | 0 | `ConfigObject.parse` | `packages/cjpm/src/config/cjmp.cj:500:12` |
| 32 | 0 | `ConfigString.parse` | `packages/cjpm/src/config/cjmp.cj:517:12` |
| 33 | 0 | `ConfigTable.parse` | `packages/cjpm/src/config/cjmp.cj:534:12` |
| 34 | 0 | `QName.init` | `packages/cjpm/src/config/cjmp.cj:580:13` |
| 35 | 0 | `Sequence.init` | `packages/cjpm/src/config/cjmp.cj:654:13` |
| 36 | 0 | `SourceSetSchema.init` | `packages/cjpm/src/config/cjmp.cj:685:13` |
| 37 | 0 | `PackageSchema.init` | `packages/cjpm/src/config/cjmp.cj:731:13` |
| 38 | 0 | `CJMPConfigSchema.init` | `packages/cjpm/src/config/cjmp.cj:743:13` |
| 39 | 0 | `ModuleSchemaResolved.init` | `packages/cjpm/src/config/cjmp.cj:767:12` |
| 40 | 0 | `FeatureDecl.init` | `packages/cjpm/src/config/cjmp.cj:777:5` |
| 41 | 0 | `SourceSetDecl.init` | `packages/cjpm/src/config/cjmp.cj:784:5` |
| 42 | 0 | `VerifiedModuleInfo.init` | `packages/cjpm/src/config/cjmp.cj:908:5` |
| 43 | 0 | `SourceLocations.init` | `packages/cjpm/src/config/cjmp.cj:918:5` |
| 44 | 0 | `SourceSetEntry.init` | `packages/cjpm/src/config/cjmp.cj:1010:5` |
| 45 | 0 | `SourceLocationsPrinter.init` | `packages/cjpm/src/config/cjmp.cj:1297:5` |
| 46 | 0 | `SourcesPrinter.init` | `packages/cjpm/src/config/cjmp.cj:1337:5` |
| 47 | 0 | `EnabledFeaturesPrinter.init` | `packages/cjpm/src/config/cjmp.cj:1348:5` |
| 48 | 0 | `NoSourceSetWasSelectedError.init` | `packages/cjpm/src/config/cjmp.cj:1356:5` |
| 49 | 0 | `system` | `packages/cjpm/src/config/common_util.cj:18:9` |
| 50 | 0 | `CjcInfo.init` | `packages/cjpm/src/config/config.cj:263:13` |
