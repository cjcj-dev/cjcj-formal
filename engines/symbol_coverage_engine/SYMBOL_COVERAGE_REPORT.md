# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 142 | 4,840 | 280 | 1 | 4,559 | 0 | 94.19% | 13,434 | 0 |
| cjcj | 24 | 802 | 25,186 | 868 | 2 | 24,301 | 15 | 96.55% | 94,381 | 0 |
| cangjie-runtime | 49 | 568 | 14,084 | 1,083 | 61 | 12,755 | 185 | 91.88% | 24,186 | 0 |
| cangjie-stdx | 48 | 358 | 8,843 | 444 | 37 | 8,030 | 332 | 94.56% | 19,520 | 9 |
| cjcj-tools | 10 | 241 | 3,340 | 88 | 5 | 3,247 | 0 | 97.22% | 15,072 | 0 |
| **合计** | 145 | 2,111 | 56,293 | 2,763 | 106 | 52,892 | 532 | 94.90% | 166,593 | 9 |

仅统计有函数体的实现时，共 53,345 个，其中 L0 35 个、L1 26 个、L2 52,752 个、L3 532 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 250 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。201 个套件有可定位的正向验证与负对照记录。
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
| 1 | 0 | `ApplyCangjieMethodStub` | `packages/rt_api/src/rt_apply.cj:36:9` |
| 2 | 0 | `ApplyCangjieMethodStubFloat32` | `packages/rt_api/src/rt_apply.cj:39:9` |
| 3 | 0 | `ApplyCangjieMethodStubFloat64` | `packages/rt_api/src/rt_apply.cj:42:9` |
| 4 | 0 | `CJ_MCC_ThrowException` | `packages/rt_api/src/rt_apply.cj:45:9` |
| 5 | 0 | `pthread_create` | `packages/rt_api/src/rt_carrier.cj:40:9` |
| 6 | 0 | `pthread_join` | `packages/rt_api/src/rt_carrier.cj:43:9` |
| 7 | 0 | `pthread_self` | `packages/rt_api/src/rt_carrier.cj:46:9` |
| 8 | 0 | `ExecuteCangjieStub` | `packages/rt_api/src/rt_carrier.cj:49:9` |
| 9 | 0 | `pthread_key_delete` | `packages/rt_api/src/rt_carrier.cj:60:9` |
| 10 | 0 | `pthread_key_create` | `packages/rt_api/src/rt_carrier.cj:63:9` |
| 11 | 0 | `pthread_setspecific` | `packages/rt_api/src/rt_carrier.cj:66:9` |
| 12 | 0 | `pthread_getspecific` | `packages/rt_api/src/rt_carrier.cj:69:9` |
| 13 | 0 | `cj_tls_set_carrier` | `packages/rt_api/src/rt_carrier.cj:133:9` |
| 14 | 0 | `pthread_getattr_np` | `packages/rt_api/src/rt_carrier.cj:364:5` |
| 15 | 0 | `pthread_attr_getstack` | `packages/rt_api/src/rt_carrier.cj:366:5` |
| 16 | 0 | `pthread_attr_destroy` | `packages/rt_api/src/rt_carrier.cj:368:5` |
| 17 | 0 | `pthread_get_stackaddr_np` | `packages/rt_api/src/rt_carrier.cj:392:5` |
| 18 | 0 | `pthread_get_stacksize_np` | `packages/rt_api/src/rt_carrier.cj:394:5` |
| 19 | 0 | `GetCurrentThreadStackLimits` | `packages/rt_api/src/rt_carrier.cj:416:5` |
| 20 | 0 | `exit` | `packages/rt_api/src/rt_entrypoints.cj:911:9` |
| 21 | 0 | `getenv` | `packages/rt_api/src/rt_entrypoints.cj:1003:9` |
| 22 | 0 | `cj_api_hook_call` | `packages/rt_api/src/rt_live_api.cj:56:9` |
| 23 | 0 | `calloc` | `packages/rt_api/src/rt_trace.cj:56:9` |
| 24 | 0 | `free` | `packages/rt_api/src/rt_trace.cj:58:9` |
| 25 | 0 | `cj_sys_syscall6` | `packages/rt_asm/src/rt_asm.cj:134:9` |
| 26 | 0 | `cj_ctx_init` | `packages/rt_asm/src/rt_asm.cj:145:9` |
| 27 | 0 | `cj_ctx_swap` | `packages/rt_asm/src/rt_asm.cj:153:9` |
| 28 | 0 | `cj_stack_pivot_call` | `packages/rt_asm/src/rt_asm.cj:158:9` |
| 29 | 0 | `cj_sync_set_hooks` | `packages/rt_asm/src/rt_asm.cj:166:9` |
| 30 | 0 | `cj_sync_hook_call` | `packages/rt_asm/src/rt_asm.cj:169:9` |
| 31 | 0 | `cj_set_safepoint_handler` | `packages/rt_asm/src/rt_asm.cj:177:9` |
| 32 | 0 | `cj_safepoint_poll_trampoline` | `packages/rt_asm/src/rt_asm.cj:181:9` |
| 33 | 0 | `cj_read_sp` | `packages/rt_asm/src/rt_asm.cj:184:9` |
| 34 | 0 | `cj_read_fp` | `packages/rt_asm/src/rt_asm.cj:188:9` |
| 35 | 0 | `cj_tls_base` | `packages/rt_asm/src/rt_asm.cj:191:9` |
| 36 | 0 | `cj_get_managed_tls` | `packages/rt_asm/src/rt_asm.cj:194:9` |
| 37 | 0 | `cj_cpu_pause` | `packages/rt_asm/src/rt_asm.cj:197:9` |
| 38 | 0 | `cj_cpu_ticks` | `packages/rt_asm/src/rt_asm.cj:200:9` |
| 39 | 0 | `cj_rt_root_slot` | `packages/rt_asm/src/rt_asm.cj:203:9` |
| 40 | 0 | `cj_atomic_load_u32` | `packages/rt_asm/src/rt_asm.cj:207:9` |
| 41 | 0 | `cj_atomic_store_u32` | `packages/rt_asm/src/rt_asm.cj:209:9` |
| 42 | 0 | `cj_atomic_cas_u32` | `packages/rt_asm/src/rt_asm.cj:211:9` |
| 43 | 0 | `cj_atomic_xchg_u32` | `packages/rt_asm/src/rt_asm.cj:213:9` |
| 44 | 0 | `cj_atomic_fetch_add_u32` | `packages/rt_asm/src/rt_asm.cj:215:9` |
| 45 | 0 | `cj_atomic_fetch_or_u32` | `packages/rt_asm/src/rt_asm.cj:217:9` |
| 46 | 0 | `cj_atomic_fetch_and_u32` | `packages/rt_asm/src/rt_asm.cj:219:9` |
| 47 | 0 | `cj_atomic_load_u64` | `packages/rt_asm/src/rt_asm.cj:222:9` |
| 48 | 0 | `cj_atomic_store_u64` | `packages/rt_asm/src/rt_asm.cj:224:9` |
| 49 | 0 | `cj_atomic_cas_u64` | `packages/rt_asm/src/rt_asm.cj:226:9` |
| 50 | 0 | `cj_atomic_xchg_u64` | `packages/rt_asm/src/rt_asm.cj:228:9` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `BodyEdit.Apply` | `packages/ast/src/BodyTypeckResults.cj:214:12` |
| 2 | 0 | `GetUserDefaultUILanguage` | `packages/basic/src/I18n.cj:56:9` |
| 3 | 0 | `GetModuleHandleA` | `packages/basic/src/Utils.cj:150:5` |
| 4 | 0 | `GetProcAddress` | `packages/basic/src/Utils.cj:151:5` |
| 5 | 0 | `CjcjCangjieVersion` | `packages/basic/src/Version.cj:5:9` |
| 6 | 0 | `abort` | `packages/basic/src/WarningOptionMgr.cj:6:5` |
| 7 | 0 | `ChirTypeReader.GetObjectTy` | `packages/chir/src/ArenaIds.cj:89:5` |
| 8 | 0 | `ChirTypeReader.GetAnyTy` | `packages/chir/src/ArenaIds.cj:90:5` |
| 9 | 0 | `ChirTypeReader.GetSourceFileName` | `packages/chir/src/ArenaIds.cj:91:5` |
| 10 | 0 | `ChirTypeReader.ExtendsOf` | `packages/chir/src/ArenaIds.cj:92:5` |
| 11 | 0 | `ChirTypeReader.ExtendsOfBuiltin` | `packages/chir/src/ArenaIds.cj:93:5` |
| 12 | 0 | `ChirTypeReader.TypeCount` | `packages/chir/src/ArenaIds.cj:94:5` |
| 13 | 0 | `ChirTypeReader.ReadType` | `packages/chir/src/ArenaIds.cj:95:5` |
| 14 | 0 | `ChirTypeReader.LookupType` | `packages/chir/src/ArenaIds.cj:96:5` |
| 15 | 0 | `ChirTypeReader.TypeArgument` | `packages/chir/src/ArenaIds.cj:97:5` |
| 16 | 0 | `ChirTypeReader.TypeAuxiliary` | `packages/chir/src/ArenaIds.cj:98:5` |
| 17 | 0 | `ChirTypeReader.ReadString` | `packages/chir/src/ArenaIds.cj:99:5` |
| 18 | 0 | `ChirTypeReader.ReadFunction` | `packages/chir/src/ArenaIds.cj:100:5` |
| 19 | 0 | `ChirTypeReader.ReadGlobal` | `packages/chir/src/ArenaIds.cj:101:5` |
| 20 | 0 | `ChirTypeReader.ReadDefinition` | `packages/chir/src/ArenaIds.cj:102:5` |
| 21 | 0 | `ChirTypeReader.ReadEnumConstructor` | `packages/chir/src/ArenaIds.cj:103:5` |
| 22 | 0 | `ChirTypeReader.DecodeEnumConstructorAnnoInfo` | `packages/chir/src/ArenaIds.cj:104:5` |
| 23 | 0 | `ChirTypeReader.PackageInitFuncId` | `packages/chir/src/ArenaIds.cj:105:5` |
| 24 | 0 | `ChirTypeReader.PackageLiteralInitFuncId` | `packages/chir/src/ArenaIds.cj:106:5` |
| 25 | 0 | `ChirTypeReader.DecodeFunctionLocation` | `packages/chir/src/ArenaIds.cj:107:5` |
| 26 | 0 | `ChirTypeReader.ReadConstant` | `packages/chir/src/ArenaIds.cj:108:5` |
| 27 | 0 | `ChirTypeReader.ReadMember` | `packages/chir/src/ArenaIds.cj:109:5` |
| 28 | 0 | `ChirTypeReader.ReadVTable` | `packages/chir/src/ArenaIds.cj:110:5` |
| 29 | 0 | `ChirTypeReader.ReadVirtualMethod` | `packages/chir/src/ArenaIds.cj:111:5` |
| 30 | 0 | `ChirTypeReader.DeclarationIdAt` | `packages/chir/src/ArenaIds.cj:112:5` |
| 31 | 0 | `ChirBodyReader.Types` | `packages/chir/src/ArenaIds.cj:116:5` |
| 32 | 0 | `ChirBodyReader.FunctionId` | `packages/chir/src/ArenaIds.cj:117:5` |
| 33 | 0 | `ChirBodyReader.RootGroup` | `packages/chir/src/ArenaIds.cj:118:5` |
| 34 | 0 | `ChirBodyReader.ExprCount` | `packages/chir/src/ArenaIds.cj:119:5` |
| 35 | 0 | `ChirBodyReader.ValueCount` | `packages/chir/src/ArenaIds.cj:120:5` |
| 36 | 0 | `ChirBodyReader.BlockCount` | `packages/chir/src/ArenaIds.cj:121:5` |
| 37 | 0 | `ChirBodyReader.GroupCount` | `packages/chir/src/ArenaIds.cj:122:5` |
| 38 | 0 | `ChirBodyReader.ReadExpr` | `packages/chir/src/ArenaIds.cj:123:5` |
| 39 | 0 | `ChirBodyReader.ReadLink` | `packages/chir/src/ArenaIds.cj:124:5` |
| 40 | 0 | `ChirBodyReader.ReadValue` | `packages/chir/src/ArenaIds.cj:125:5` |
| 41 | 0 | `ChirBodyReader.ValueIdAt` | `packages/chir/src/ArenaIds.cj:126:5` |
| 42 | 0 | `ChirBodyReader.ReadBlock` | `packages/chir/src/ArenaIds.cj:127:5` |
| 43 | 0 | `ChirBodyReader.ReadGroup` | `packages/chir/src/ArenaIds.cj:128:5` |
| 44 | 0 | `ChirBodyReader.IsTerminator` | `packages/chir/src/ArenaIds.cj:129:5` |
| 45 | 0 | `ChirBodyReader.IsDeleted` | `packages/chir/src/ArenaIds.cj:130:5` |
| 46 | 0 | `ChirBodyReader.OperandCount` | `packages/chir/src/ArenaIds.cj:131:5` |
| 47 | 0 | `ChirBodyReader.FirstSuccessor` | `packages/chir/src/ArenaIds.cj:132:5` |
| 48 | 0 | `ChirBodyReader.Operand` | `packages/chir/src/ArenaIds.cj:133:5` |
| 49 | 0 | `ChirBodyReader.User` | `packages/chir/src/ArenaIds.cj:134:5` |
| 50 | 0 | `ChirBodyReader.Predecessor` | `packages/chir/src/ArenaIds.cj:135:5` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `CJ_AST_ParseExpr` | `stdlib/libs/std/ast/ffi.cj:19:5` |
| 2 | 0 | `CJ_AST_ParseDecl` | `stdlib/libs/std/ast/ffi.cj:21:5` |
| 3 | 0 | `CJ_AST_ParseReceiverDecl` | `stdlib/libs/std/ast/ffi.cj:23:5` |
| 4 | 0 | `CJ_AST_ParsePropMemberDecl` | `stdlib/libs/std/ast/ffi.cj:25:5` |
| 5 | 0 | `CJ_AST_ParsePrimaryConstructor` | `stdlib/libs/std/ast/ffi.cj:27:5` |
| 6 | 0 | `CJ_AST_ParsePattern` | `stdlib/libs/std/ast/ffi.cj:29:5` |
| 7 | 0 | `CJ_AST_ParseType` | `stdlib/libs/std/ast/ffi.cj:31:5` |
| 8 | 0 | `CJ_AST_ParseTopLevel` | `stdlib/libs/std/ast/ffi.cj:33:5` |
| 9 | 0 | `CJ_AST_ParseAnnotationArguments` | `stdlib/libs/std/ast/ffi.cj:35:5` |
| 10 | 0 | `CJ_AST_Lex` | `stdlib/libs/std/ast/ffi.cj:37:5` |
| 11 | 0 | `CJ_CheckParentContext` | `stdlib/libs/std/ast/ffi.cj:39:5` |
| 12 | 0 | `CJ_SetItemInfo` | `stdlib/libs/std/ast/ffi.cj:41:5` |
| 13 | 0 | `CJ_GetChildMessages` | `stdlib/libs/std/ast/ffi.cj:43:5` |
| 14 | 0 | `CJ_CheckAddSpace` | `stdlib/libs/std/ast/ffi.cj:45:5` |
| 15 | 0 | `CJ_AST_DiagReport` | `stdlib/libs/std/ast/ffi.cj:47:5` |
| 16 | 0 | `CJ_GetMacroPosition` | `stdlib/libs/std/ast/ffi.cj:50:5` |
| 17 | 0 | `CJ_AST_Float64ToCPointer` | `stdlib/libs/std/ast/ffi.cj:53:5` |
| 18 | 0 | `Node.toTokens` | `stdlib/libs/std/ast/nodes.cj:36:12` |
| 19 | 0 | `Node.dump` | `stdlib/libs/std/ast/nodes.cj:47:15` |
| 20 | 0 | `ToBytes.toBytes` | `stdlib/libs/std/ast/to_bytes.cj:12:5` |
| 21 | 0 | `BigEndianOrder.writeBigEndian` | `stdlib/libs/std/binary/binary.cj:22:5` |
| 22 | 0 | `BigEndianOrder.readBigEndian` | `stdlib/libs/std/binary/binary.cj:29:12` |
| 23 | 0 | `LittleEndianOrder.writeLittleEndian` | `stdlib/libs/std/binary/binary.cj:42:5` |
| 24 | 0 | `LittleEndianOrder.readLittleEndian` | `stdlib/libs/std/binary/binary.cj:49:12` |
| 25 | 0 | `SwapEndianOrder.swapBytes` | `stdlib/libs/std/binary/binary.cj:61:5` |
| 26 | 0 | `ConcurrentMap.get` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:27:5` |
| 27 | 0 | `ConcurrentMap.contains` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:38:5` |
| 28 | 0 | `ConcurrentMap.put` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:52:5` |
| 29 | 0 | `ConcurrentMap.add` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:53:5` |
| 30 | 0 | `ConcurrentMap.putIfAbsent` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:70:5` |
| 31 | 0 | `ConcurrentMap.remove` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:82:5` |
| 32 | 0 | `ConcurrentMap.remove` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:97:5` |
| 33 | 0 | `ConcurrentMap.replace` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:113:5` |
| 34 | 0 | `ConcurrentMap.replace` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:131:5` |
| 35 | 0 | `ConcurrentMap.replace` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:148:5` |
| 36 | 0 | `ConcurrentMap.entryView` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:161:5` |
| 37 | 0 | `ConcurrentMap.[]` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:171:5` |
| 38 | 0 | `ConcurrentMap.[]` | `stdlib/libs/std/collection/concurrent/concurrent_map_interface.cj:180:5` |
| 39 | 0 | `ReadOnlyList.first` | `stdlib/libs/std/collection/list_interface.cj:17:5` |
| 40 | 0 | `ReadOnlyList.last` | `stdlib/libs/std/collection/list_interface.cj:18:5` |
| 41 | 0 | `ReadOnlyList.[]` | `stdlib/libs/std/collection/list_interface.cj:21:5` |
| 42 | 0 | `List.add` | `stdlib/libs/std/collection/list_interface.cj:71:5` |
| 43 | 0 | `List.add` | `stdlib/libs/std/collection/list_interface.cj:72:5` |
| 44 | 0 | `List.add` | `stdlib/libs/std/collection/list_interface.cj:73:5` |
| 45 | 0 | `List.add` | `stdlib/libs/std/collection/list_interface.cj:74:5` |
| 46 | 0 | `List.remove` | `stdlib/libs/std/collection/list_interface.cj:75:5` |
| 47 | 0 | `List.remove` | `stdlib/libs/std/collection/list_interface.cj:76:5` |
| 48 | 0 | `List.removeIf` | `stdlib/libs/std/collection/list_interface.cj:77:5` |
| 49 | 0 | `List.clear` | `stdlib/libs/std/collection/list_interface.cj:78:5` |
| 50 | 0 | `List.[]` | `stdlib/libs/std/collection/list_interface.cj:79:5` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 8 | `ContextKey.init` | `src/stdx/net/tls/context_cache.cj:32:5` |
| 2 | 1 | `CipherSuite.init` | `src/stdx/net/tls/cipher_suite.cj:14:5` |
| 3 | 0 | `Mailbox.add` | `src/stdx/actors/mailbox.cj:26:5` |
| 4 | 0 | `Mailbox.remove` | `src/stdx/actors/mailbox.cj:27:5` |
| 5 | 0 | `CHIRAnno.create` | `src/stdx/chir/chir_anno.cj:44:12` |
| 6 | 0 | `CHIRAnno.defaultValue` | `src/stdx/chir/chir_anno.cj:46:12` |
| 7 | 0 | `CHIRAnno.get` | `src/stdx/chir/chir_anno.cj:48:5` |
| 8 | 0 | `CHIRAnno.set` | `src/stdx/chir/chir_anno.cj:50:5` |
| 9 | 0 | `FuncCall.getArgs` | `src/stdx/chir/expression.cj:1658:12` |
| 10 | 0 | `Value.calculateHashCode` | `src/stdx/chir/value.cj:261:20` |
| 11 | 0 | `CJ_TAR_GetMode` | `src/stdx/compress/tar/native.cj:90:9` |
| 12 | 0 | `CJ_TAR_GetUid` | `src/stdx/compress/tar/native.cj:92:9` |
| 13 | 0 | `CJ_TAR_GetGid` | `src/stdx/compress/tar/native.cj:94:9` |
| 14 | 0 | `CJ_TAR_GetUserName` | `src/stdx/compress/tar/native.cj:96:9` |
| 15 | 0 | `CJ_TAR_GetGroupName` | `src/stdx/compress/tar/native.cj:98:9` |
| 16 | 0 | `CJ_TAR_GetDeviceMajor` | `src/stdx/compress/tar/native.cj:100:9` |
| 17 | 0 | `CJ_TAR_GetDeviceMinor` | `src/stdx/compress/tar/native.cj:102:9` |
| 18 | 0 | `CJ_TAR_SetMode` | `src/stdx/compress/tar/native.cj:105:9` |
| 19 | 0 | `CJ_TAR_SetUid` | `src/stdx/compress/tar/native.cj:107:9` |
| 20 | 0 | `CJ_TAR_SetGid` | `src/stdx/compress/tar/native.cj:109:9` |
| 21 | 0 | `CJ_TAR_SetUserName` | `src/stdx/compress/tar/native.cj:111:9` |
| 22 | 0 | `CJ_TAR_SetGroupName` | `src/stdx/compress/tar/native.cj:113:9` |
| 23 | 0 | `CJ_TAR_SetAccessTime` | `src/stdx/compress/tar/native.cj:116:9` |
| 24 | 0 | `CJ_TAR_SetChangeTime` | `src/stdx/compress/tar/native.cj:119:9` |
| 25 | 0 | `CJ_CreateZlibStream` | `src/stdx/compress/zlib/native.cj:70:9` |
| 26 | 0 | `CJ_SetInput` | `src/stdx/compress/zlib/native.cj:73:9` |
| 27 | 0 | `CJ_SetOutput` | `src/stdx/compress/zlib/native.cj:76:9` |
| 28 | 0 | `CJ_FreeZlibStream` | `src/stdx/compress/zlib/native.cj:79:9` |
| 29 | 0 | `CJ_ZlibStreamEncodeInit` | `src/stdx/compress/zlib/native.cj:82:9` |
| 30 | 0 | `CJ_ZlibStreamEncode` | `src/stdx/compress/zlib/native.cj:85:9` |
| 31 | 0 | `CJ_ZlibStreamEncodeFini` | `src/stdx/compress/zlib/native.cj:99:9` |
| 32 | 0 | `CJ_ZlibStreamDecodeInit` | `src/stdx/compress/zlib/native.cj:102:9` |
| 33 | 0 | `CJ_ZlibStreamDecode` | `src/stdx/compress/zlib/native.cj:104:9` |
| 34 | 0 | `CJ_ZlibStreamDecodeFini` | `src/stdx/compress/zlib/native.cj:118:9` |
| 35 | 0 | `CryptoKit.getRandomGen` | `src/stdx/crypto/common/crypto_kit.cj:12:5` |
| 36 | 0 | `CryptoKit.publicKeyFromDer` | `src/stdx/crypto/common/crypto_kit.cj:13:5` |
| 37 | 0 | `CryptoKit.publicKeyFromPem` | `src/stdx/crypto/common/crypto_kit.cj:14:5` |
| 38 | 0 | `CryptoKit.privateKeyFromDer` | `src/stdx/crypto/common/crypto_kit.cj:15:5` |
| 39 | 0 | `CryptoKit.privateKeyFromPem` | `src/stdx/crypto/common/crypto_kit.cj:16:5` |
| 40 | 0 | `CryptoKit.privateKeyFromDer` | `src/stdx/crypto/common/crypto_kit.cj:17:5` |
| 41 | 0 | `CryptoKit.privateKeyFromPem` | `src/stdx/crypto/common/crypto_kit.cj:18:5` |
| 42 | 0 | `CryptoKit.dhParametersFromDer` | `src/stdx/crypto/common/crypto_kit.cj:19:5` |
| 43 | 0 | `CryptoKit.dhParametersFromPem` | `src/stdx/crypto/common/crypto_kit.cj:20:5` |
| 44 | 0 | `CryptoKit.certificateFromDer` | `src/stdx/crypto/common/crypto_kit.cj:21:5` |
| 45 | 0 | `CryptoKit.certificateFromPem` | `src/stdx/crypto/common/crypto_kit.cj:22:5` |
| 46 | 0 | `Key.encodeToDer` | `src/stdx/crypto/common/keys.cj:19:5` |
| 47 | 0 | `Key.encodeToPem` | `src/stdx/crypto/common/keys.cj:25:5` |
| 48 | 0 | `Key.decodeDer` | `src/stdx/crypto/common/keys.cj:31:12` |
| 49 | 0 | `Key.decodeFromPem` | `src/stdx/crypto/common/keys.cj:37:12` |
| 50 | 0 | `PublicKey.decodeDer` | `src/stdx/crypto/common/keys.cj:48:12` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `openat` | `packages/cjfmt/src/Directory.cj:58:5` |
| 2 | 0 | `mkdirat` | `packages/cjfmt/src/Directory.cj:59:5` |
| 3 | 0 | `close` | `packages/cjfmt/src/Directory.cj:60:5` |
| 4 | 0 | `statx` | `packages/cjfmt/src/Directory.cj:61:5` |
| 5 | 0 | `pread` | `packages/cjfmt/src/Directory.cj:62:5` |
| 6 | 0 | `pwrite` | `packages/cjfmt/src/Directory.cj:63:5` |
| 7 | 0 | `ftruncate` | `packages/cjfmt/src/Directory.cj:64:5` |
| 8 | 0 | `GetFileInformationByHandle` | `packages/cjfmt/src/Directory.cj:201:5` |
| 9 | 0 | `fstat` | `packages/cjfmt/src/Directory.cj:219:5` |
| 10 | 0 | `ConfigObject.isOptional` | `packages/cjpm/src/config/cjmp.cj:498:12` |
| 11 | 0 | `ConfigObject.typename` | `packages/cjpm/src/config/cjmp.cj:499:12` |
| 12 | 0 | `ConfigObject.parse` | `packages/cjpm/src/config/cjmp.cj:500:12` |
| 13 | 0 | `ConfigString.parse` | `packages/cjpm/src/config/cjmp.cj:517:12` |
| 14 | 0 | `ConfigTable.parse` | `packages/cjpm/src/config/cjmp.cj:534:12` |
| 15 | 0 | `system` | `packages/cjpm/src/config/common_util.cj:18:9` |
| 16 | 0 | `getpagesize` | `packages/cjpm/src/config/profile.cj:428:9` |
| 17 | 0 | `proc_listpids` | `packages/cjpm/src/config/profile.cj:471:9` |
| 18 | 0 | `proc_name` | `packages/cjpm/src/config/profile.cj:475:9` |
| 19 | 0 | `proc_pidinfo` | `packages/cjpm/src/config/profile.cj:479:9` |
| 20 | 0 | `malloc` | `packages/cjpm/src/config/profile.cj:483:9` |
| 21 | 0 | `free` | `packages/cjpm/src/config/profile.cj:487:9` |
| 22 | 0 | `ErasedTask.compute` | `packages/cjpm/src/implement/build_parallel.cj:1157:15` |
| 23 | 0 | `ErasedTask.cleanCompute` | `packages/cjpm/src/implement/build_parallel.cj:1158:15` |
| 24 | 0 | `ErasedTask.asDataModel` | `packages/cjpm/src/implement/build_parallel.cj:1159:15` |
| 25 | 0 | `ErasedTask.tryComputedHash` | `packages/cjpm/src/implement/build_parallel.cj:1160:15` |
| 26 | 0 | `ErasedTask.computedHash` | `packages/cjpm/src/implement/build_parallel.cj:1161:15` |
| 27 | 0 | `ErasedTask.readValidCachedValue` | `packages/cjpm/src/implement/build_parallel.cj:1162:15` |
| 28 | 0 | `IncData.incHash` | `packages/cjpm/src/implement/build_parallel.cj:2392:5` |
| 29 | 0 | `SerializableIncData.incHash` | `packages/cjpm/src/implement/build_parallel.cj:2399:5` |
| 30 | 0 | `CreateSemaphoreA` | `packages/cjpm/src/implement/jobserver.cj:32:5` |
| 31 | 0 | `GetCurrentProcessId` | `packages/cjpm/src/implement/jobserver.cj:33:5` |
| 32 | 0 | `GetLastError` | `packages/cjpm/src/implement/jobserver.cj:35:5` |
| 33 | 0 | `WaitForSingleObject` | `packages/cjpm/src/implement/jobserver.cj:36:5` |
| 34 | 0 | `ReleaseSemaphore` | `packages/cjpm/src/implement/jobserver.cj:37:5` |
| 35 | 0 | `CloseHandle` | `packages/cjpm/src/implement/jobserver.cj:38:5` |
| 36 | 0 | `mkfifo` | `packages/cjpm/src/implement/jobserver.cj:61:5` |
| 37 | 0 | `open` | `packages/cjpm/src/implement/jobserver.cj:62:5` |
| 38 | 0 | `read` | `packages/cjpm/src/implement/jobserver.cj:63:5` |
| 39 | 0 | `write` | `packages/cjpm/src/implement/jobserver.cj:64:5` |
| 40 | 0 | `close` | `packages/cjpm/src/implement/jobserver.cj:65:5` |
| 41 | 0 | `__errno` | `packages/cjpm/src/implement/jobserver.cj:69:9` |
| 42 | 0 | `__errno_location` | `packages/cjpm/src/implement/jobserver.cj:72:9` |
| 43 | 0 | `__error` | `packages/cjpm/src/implement/jobserver.cj:75:9` |
| 44 | 0 | `IterableResultExtend.allResult` | `packages/cjpm/src/util/result.cj:155:5` |
| 45 | 0 | `IterableResultExtend.anyResult` | `packages/cjpm/src/util/result.cj:156:5` |
| 46 | 0 | `kqueue` | `packages/cjpm/src/watcher/events_darwin.cj:10:5` |
| 47 | 0 | `kevent` | `packages/cjpm/src/watcher/events_darwin.cj:11:5` |
| 48 | 0 | `open` | `packages/cjpm/src/watcher/events_darwin.cj:15:5` |
| 49 | 0 | `close` | `packages/cjpm/src/watcher/events_darwin.cj:16:5` |
| 50 | 0 | `__error` | `packages/cjpm/src/watcher/events_darwin.cj:17:5` |
