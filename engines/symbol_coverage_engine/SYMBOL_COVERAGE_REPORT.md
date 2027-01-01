# 五仓符号级形式化覆盖报告

| 仓库 | 包 | 文件 | 符号 | L0 | L1 | L2 | L3 | L2 + L3 占比 | 源码决策点 | L0 决策点 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 14 | 142 | 4,840 | 5 | 0 | 4,835 | 0 | 99.90% | 13,434 | 0 |
| cjcj | 24 | 802 | 25,186 | 75 | 0 | 25,096 | 15 | 99.70% | 94,381 | 0 |
| cangjie-runtime | 49 | 568 | 14,084 | 223 | 8 | 13,668 | 185 | 98.36% | 24,186 | 0 |
| cangjie-stdx | 48 | 358 | 8,843 | 76 | 1 | 8,434 | 332 | 99.13% | 19,520 | 0 |
| cjcj-tools | 10 | 241 | 3,340 | 11 | 2 | 3,327 | 0 | 99.61% | 15,072 | 0 |
| **合计** | 145 | 2,111 | 56,293 | 390 | 11 | 55,360 | 532 | 99.29% | 166,593 | 0 |

仅统计有函数体的实现时，共 53,345 个，其中 L0 0 个、L1 0 个、L2 52,813 个、L3 532 个。

## 统计口径

- 按声明位置去重，每个符号只计最高等级。共读取 252 份锚点清单，另查 ABI 守卫与早期 TLA+ 模型。203 个套件有可定位的正向验证与负对照记录。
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
| 1 | 0 | `cj_safepoint_poll_trampoline` | `packages/rt_asm/src/rt_asm.cj:181:9` |
| 2 | 0 | `cj_cpu_pause` | `packages/rt_asm/src/rt_asm.cj:197:9` |
| 3 | 0 | `cj_atomic_fence_acq` | `packages/rt_asm/src/rt_asm.cj:237:9` |
| 4 | 0 | `cj_atomic_fence_rel` | `packages/rt_asm/src/rt_asm.cj:239:9` |
| 5 | 0 | `cj_atomic_fence_seqcst` | `packages/rt_asm/src/rt_asm.cj:241:9` |

## cjcj · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `BodyEdit.Apply` | `packages/ast/src/BodyTypeckResults.cj:214:12` |
| 2 | 0 | `abort` | `packages/basic/src/WarningOptionMgr.cj:6:5` |
| 3 | 0 | `ChirTypeReader.GetObjectTy` | `packages/chir/src/ArenaIds.cj:89:5` |
| 4 | 0 | `ChirTypeReader.GetAnyTy` | `packages/chir/src/ArenaIds.cj:90:5` |
| 5 | 0 | `ChirTypeReader.TypeCount` | `packages/chir/src/ArenaIds.cj:94:5` |
| 6 | 0 | `ChirTypeReader.PackageInitFuncId` | `packages/chir/src/ArenaIds.cj:105:5` |
| 7 | 0 | `ChirTypeReader.PackageLiteralInitFuncId` | `packages/chir/src/ArenaIds.cj:106:5` |
| 8 | 0 | `ChirBodyReader.Types` | `packages/chir/src/ArenaIds.cj:116:5` |
| 9 | 0 | `ChirBodyReader.FunctionId` | `packages/chir/src/ArenaIds.cj:117:5` |
| 10 | 0 | `ChirBodyReader.RootGroup` | `packages/chir/src/ArenaIds.cj:118:5` |
| 11 | 0 | `ChirBodyReader.ExprCount` | `packages/chir/src/ArenaIds.cj:119:5` |
| 12 | 0 | `ChirBodyReader.ValueCount` | `packages/chir/src/ArenaIds.cj:120:5` |
| 13 | 0 | `ChirBodyReader.BlockCount` | `packages/chir/src/ArenaIds.cj:121:5` |
| 14 | 0 | `ChirBodyReader.GroupCount` | `packages/chir/src/ArenaIds.cj:122:5` |
| 15 | 0 | `ArenaTarjanSort.DetectCircularDep` | `packages/chir/src/translate/ArenaAST2CHIR.cj:557:12` |
| 16 | 0 | `ArenaSymbol.GetType` | `packages/codegen/src/ArenaDeclarationRefs.cj:129:12` |
| 17 | 0 | `ArenaSymbol.GetSrcCodeIdentifier` | `packages/codegen/src/ArenaDeclarationRefs.cj:130:12` |
| 18 | 0 | `ArenaSymbol.GetPackageName` | `packages/codegen/src/ArenaDeclarationRefs.cj:131:12` |
| 19 | 0 | `ArenaSymbol.GetRawMangledName` | `packages/codegen/src/ArenaDeclarationRefs.cj:132:12` |
| 20 | 0 | `ArenaSymbol.GetParentCustomTypeDef` | `packages/codegen/src/ArenaDeclarationRefs.cj:133:12` |
| 21 | 0 | `ArenaSymbol.GetDebugLocation` | `packages/codegen/src/ArenaDeclarationRefs.cj:134:12` |
| 22 | 0 | `ArenaSymbol.GetLinkTypeInfo` | `packages/codegen/src/ArenaDeclarationRefs.cj:135:12` |
| 23 | 0 | `ArenaSymbol.GetAttributeInfo` | `packages/codegen/src/ArenaDeclarationRefs.cj:137:12` |
| 24 | 0 | `open` | `packages/driver/src/DiffOpt.cj:15:5` |
| 25 | 0 | `syscall` | `packages/driver/src/ToolFuture.cj:115:5` |
| 26 | 0 | `ToolFuture.GetState` | `packages/driver/src/ToolFuture.cj:157:12` |
| 27 | 0 | `ToolFuture.TryGetState` | `packages/driver/src/ToolFuture.cj:159:12` |
| 28 | 0 | `ToolFuture.Wait` | `packages/driver/src/ToolFuture.cj:161:12` |
| 29 | 0 | `CompilerStages.InitCompilerInstance` | `packages/frontend/src/CompileStages.cj:55:5` |
| 30 | 0 | `CompilerStages.PerformPluginLoad` | `packages/frontend/src/CompileStages.cj:56:5` |
| 31 | 0 | `CompilerStages.PerformParse` | `packages/frontend/src/CompileStages.cj:57:5` |
| 32 | 0 | `CompilerStages.PerformConditionCompile` | `packages/frontend/src/CompileStages.cj:58:5` |
| 33 | 0 | `CompilerStages.PerformImportPackage` | `packages/frontend/src/CompileStages.cj:59:5` |
| 34 | 0 | `CompilerStages.PerformMacroExpand` | `packages/frontend/src/CompileStages.cj:60:5` |
| 35 | 0 | `CompilerStages.PerformIncrementalScopeAnalysis` | `packages/frontend/src/CompileStages.cj:61:5` |
| 36 | 0 | `CompilerStages.PerformSema` | `packages/frontend/src/CompileStages.cj:62:5` |
| 37 | 0 | `CompilerStages.PerformDesugarAfterSema` | `packages/frontend/src/CompileStages.cj:63:5` |
| 38 | 0 | `CompilerStages.PerformGenericInstantiation` | `packages/frontend/src/CompileStages.cj:64:5` |
| 39 | 0 | `CompilerStages.PerformOverflowStrategy` | `packages/frontend/src/CompileStages.cj:65:5` |
| 40 | 0 | `CompilerStages.PerformMangling` | `packages/frontend/src/CompileStages.cj:66:5` |
| 41 | 0 | `CompilerStages.PerformCjoSaving` | `packages/frontend/src/CompileStages.cj:67:5` |
| 42 | 0 | `CompilerStages.PerformCHIRCompilation` | `packages/frontend/src/CompileStages.cj:68:5` |
| 43 | 0 | `CompilerStages.PerformCodeGen` | `packages/frontend/src/CompileStages.cj:69:5` |
| 44 | 0 | `CompilerStages.PerformResultsSaving` | `packages/frontend/src/CompileStages.cj:70:5` |
| 45 | 0 | `fcntl` | `packages/macro/src/MacroWorkerPosix.cj:38:5` |
| 46 | 0 | `prctl` | `packages/macro/src/MacroWorkerPosix.cj:44:5` |
| 47 | 0 | `CompilerPlugin.describe` | `packages/meta_transformation/src/CompilerPlugin.cj:124:5` |
| 48 | 0 | `CjoDiagnostics.AsBasicDiagnosticEngine` | `packages/modules/src/CjoServices.cj:10:5` |
| 49 | 0 | `CjoDiagnostics.GetSourceManager` | `packages/modules/src/CjoServices.cj:11:5` |
| 50 | 0 | `CjoDiagnostics.GetErrorCount` | `packages/modules/src/CjoServices.cj:12:5` |

## cangjie-runtime · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `Node.toTokens` | `stdlib/libs/std/ast/nodes.cj:36:12` |
| 2 | 0 | `ToBytes.toBytes` | `stdlib/libs/std/ast/to_bytes.cj:12:5` |
| 3 | 0 | `SwapEndianOrder.swapBytes` | `stdlib/libs/std/binary/binary.cj:61:5` |
| 4 | 0 | `ReadOnlyList.first` | `stdlib/libs/std/collection/list_interface.cj:17:5` |
| 5 | 0 | `ReadOnlyList.last` | `stdlib/libs/std/collection/list_interface.cj:18:5` |
| 6 | 0 | `List.clear` | `stdlib/libs/std/collection/list_interface.cj:78:5` |
| 7 | 0 | `MapEntryView.key` | `stdlib/libs/std/collection/map_interface.cj:17:5` |
| 8 | 0 | `MapEntryView.value` | `stdlib/libs/std/collection/map_interface.cj:18:9` |
| 9 | 0 | `ReadOnlyMap.keys` | `stdlib/libs/std/collection/map_interface.cj:43:5` |
| 10 | 0 | `ReadOnlyMap.values` | `stdlib/libs/std/collection/map_interface.cj:44:5` |
| 11 | 0 | `Map.clear` | `stdlib/libs/std/collection/map_interface.cj:156:5` |
| 12 | 0 | `OrderedMap.first` | `stdlib/libs/std/collection/map_interface.cj:321:5` |
| 13 | 0 | `OrderedMap.last` | `stdlib/libs/std/collection/map_interface.cj:322:5` |
| 14 | 0 | `OrderedMap.removeFirst` | `stdlib/libs/std/collection/map_interface.cj:323:5` |
| 15 | 0 | `OrderedMap.removeLast` | `stdlib/libs/std/collection/map_interface.cj:324:5` |
| 16 | 0 | `Deque.first` | `stdlib/libs/std/collection/queue.cj:28:5` |
| 17 | 0 | `Deque.last` | `stdlib/libs/std/collection/queue.cj:35:5` |
| 18 | 0 | `Queue.remove` | `stdlib/libs/std/collection/queue.cj:89:5` |
| 19 | 0 | `Set.clear` | `stdlib/libs/std/collection/set_interface.cj:81:5` |
| 20 | 0 | `OrderedSet.first` | `stdlib/libs/std/collection/set_interface.cj:94:5` |
| 21 | 0 | `OrderedSet.last` | `stdlib/libs/std/collection/set_interface.cj:95:5` |
| 22 | 0 | `OrderedSet.removeFirst` | `stdlib/libs/std/collection/set_interface.cj:96:5` |
| 23 | 0 | `OrderedSet.removeLast` | `stdlib/libs/std/collection/set_interface.cj:97:5` |
| 24 | 0 | `CJ_CORE_AtExitCallbackListLock` | `stdlib/libs/std/core/atexit.cj:15:9` |
| 25 | 0 | `CJ_CORE_AtExitCallbackListUnlook` | `stdlib/libs/std/core/atexit.cj:18:9` |
| 26 | 0 | `Collection.size` | `stdlib/libs/std/core/collection.cj:20:5` |
| 27 | 0 | `Collection.isEmpty` | `stdlib/libs/std/core/collection.cj:23:5` |
| 28 | 0 | `Countable.position` | `stdlib/libs/std/core/countable.cj:18:5` |
| 29 | 0 | `CJ_CORE_PrintOomHint` | `stdlib/libs/std/core/future.cj:24:9` |
| 30 | 0 | `ThreadContext.end` | `stdlib/libs/std/core/future.cj:204:5` |
| 31 | 0 | `ThreadContext.hasEnded` | `stdlib/libs/std/core/future.cj:205:5` |
| 32 | 0 | `Hashable.hashCode` | `stdlib/libs/std/core/hashable.cj:12:5` |
| 33 | 0 | `Hasher.finish` | `stdlib/libs/std/core/hashable.cj:985:5` |
| 34 | 0 | `Hasher.reset` | `stdlib/libs/std/core/hashable.cj:986:9` |
| 35 | 0 | `Iterable.iterator` | `stdlib/libs/std/core/iterator.cj:16:5` |
| 36 | 0 | `Iterator.next` | `stdlib/libs/std/core/iterator.cj:32:12` |
| 37 | 0 | `sizeOfType` | `stdlib/libs/std/core/libc.cj:12:1` |
| 38 | 0 | `alignOfType` | `stdlib/libs/std/core/libc.cj:15:1` |
| 39 | 0 | `CJ_CONSOLE_ClearstdInerr` | `stdlib/libs/std/core/native.cj:21:9` |
| 40 | 0 | `CJ_CORE_Abort` | `stdlib/libs/std/core/native.cj:56:9` |
| 41 | 0 | `zeroValue` | `stdlib/libs/std/core/object.cj:48:15` |
| 42 | 0 | `zeroValue2` | `stdlib/libs/std/core/object.cj:52:15` |
| 43 | 0 | `referenceWaitPending` | `stdlib/libs/std/core/reference.cj:243:1` |
| 44 | 0 | `referenceRuntimeRunning` | `stdlib/libs/std/core/reference.cj:245:1` |
| 45 | 0 | `referenceNanoTime` | `stdlib/libs/std/core/reference.cj:247:1` |
| 46 | 0 | `isThreadObjectInited` | `stdlib/libs/std/core/thread.cj:13:1` |
| 47 | 0 | `getThreadObject` | `stdlib/libs/std/core/thread.cj:17:1` |
| 48 | 0 | `dumpAllThreadsInfo` | `stdlib/libs/std/core/thread.cj:21:1` |
| 49 | 0 | `dumpCurrentThreadInfo` | `stdlib/libs/std/core/thread.cj:25:1` |
| 50 | 0 | `ToString.toString` | `stdlib/libs/std/core/to_string.cj:18:5` |

## cangjie-stdx · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `CHIRAnno.defaultValue` | `src/stdx/chir/chir_anno.cj:46:12` |
| 2 | 0 | `CHIRAnno.get` | `src/stdx/chir/chir_anno.cj:48:5` |
| 3 | 0 | `FuncCall.getArgs` | `src/stdx/chir/expression.cj:1658:12` |
| 4 | 0 | `Value.calculateHashCode` | `src/stdx/chir/value.cj:261:20` |
| 5 | 0 | `CryptoKit.getRandomGen` | `src/stdx/crypto/common/crypto_kit.cj:12:5` |
| 6 | 0 | `Key.encodeToDer` | `src/stdx/crypto/common/keys.cj:19:5` |
| 7 | 0 | `Key.encodeToPem` | `src/stdx/crypto/common/keys.cj:25:5` |
| 8 | 0 | `JsonValue.toString` | `src/stdx/encoding/json/json_value.cj:39:12` |
| 9 | 0 | `JsonValue.toJsonString` | `src/stdx/encoding/json/json_value.cj:50:12` |
| 10 | 0 | `JsonValue.toStringWithoutEscaping` | `src/stdx/encoding/json/json_value.cj:59:12` |
| 11 | 0 | `JsonValue.toJsonStringWithoutEscaping` | `src/stdx/encoding/json/json_value.cj:68:12` |
| 12 | 0 | `JsonValue.kind` | `src/stdx/encoding/json/json_value.cj:92:12` |
| 13 | 0 | `JsonValue.calculateCapacity` | `src/stdx/encoding/json/json_value.cj:101:15` |
| 14 | 0 | `JsonValue.calculateCapacity` | `src/stdx/encoding/json/json_value.cj:279:15` |
| 15 | 0 | `ToJson.toJson` | `src/stdx/encoding/json/to_json.cj:32:5` |
| 16 | 0 | `IReportable.report` | `src/stdx/fuzz/report.cj:18:5` |
| 17 | 0 | `LogWriter.writeNone` | `src/stdx/log/log_writer.cj:14:12` |
| 18 | 0 | `LogWriter.startArray` | `src/stdx/log/log_writer.cj:24:12` |
| 19 | 0 | `LogWriter.endArray` | `src/stdx/log/log_writer.cj:25:12` |
| 20 | 0 | `CookieJar.rejectPublicSuffixes` | `src/stdx/net/http/cookie_jar.cj:59:5` |
| 21 | 0 | `CookieJar.isHttp` | `src/stdx/net/http/cookie_jar.cj:60:5` |
| 22 | 0 | `CookieJar.clear` | `src/stdx/net/http/cookie_jar.cj:64:5` |
| 23 | 0 | `Task.run` | `src/stdx/net/http/coroutine_pool.cj:22:5` |
| 24 | 0 | `Task.close` | `src/stdx/net/http/coroutine_pool.cj:23:5` |
| 25 | 0 | `Task.closeGracefully` | `src/stdx/net/http/coroutine_pool.cj:24:5` |
| 26 | 0 | `BodyProviderConn.isReadTimeout` | `src/stdx/net/http/http_body.cj:20:5` |
| 27 | 0 | `BodyProviderConn.getBufferConn` | `src/stdx/net/http/http_body.cj:21:5` |
| 28 | 0 | `BodyProviderConn.returnConn` | `src/stdx/net/http/http_body.cj:22:5` |
| 29 | 0 | `BodyProviderConn.closeConn` | `src/stdx/net/http/http_body.cj:23:5` |
| 30 | 0 | `HttpEngineConn.isClosed` | `src/stdx/net/http/http_engine_conn.cj:68:15` |
| 31 | 0 | `HttpEngineConn.clientCertificate` | `src/stdx/net/http/http_engine_conn.cj:70:15` |
| 32 | 0 | `HttpEngineConn.getSocket` | `src/stdx/net/http/http_engine_conn.cj:72:15` |
| 33 | 0 | `Pool.get` | `src/stdx/net/http/pool.cj:15:5` |
| 34 | 0 | `ProtocolService.serve` | `src/stdx/net/http/protocol_service.cj:122:15` |
| 35 | 0 | `WebSocketConn.close` | `src/stdx/net/http/websocket_conn.cj:16:5` |
| 36 | 0 | `WebSocketConn.drainForClose` | `src/stdx/net/http/websocket_conn.cj:24:5` |
| 37 | 0 | `TlsConfig.verifyMode` | `src/stdx/net/tls/common/tls_common.cj:36:9` |
| 38 | 0 | `TlsConfig.supportedAlpnProtocols` | `src/stdx/net/tls/common/tls_common.cj:37:9` |
| 39 | 0 | `TlsConfig.supportedVersions` | `src/stdx/net/tls/common/tls_common.cj:38:9` |
| 40 | 0 | `TlsConfig.supportedCipherSuites` | `src/stdx/net/tls/common/tls_common.cj:39:9` |
| 41 | 0 | `TlsConfig.certificate` | `src/stdx/net/tls/common/tls_common.cj:40:9` |
| 42 | 0 | `TlsConnection.handshakeResult` | `src/stdx/net/tls/common/tls_common.cj:45:5` |
| 43 | 0 | `TlsHandshakeResult.version` | `src/stdx/net/tls/common/tls_common.cj:49:5` |
| 44 | 0 | `TlsHandshakeResult.cipherSuite` | `src/stdx/net/tls/common/tls_common.cj:50:5` |
| 45 | 0 | `TlsHandshakeResult.peerCertificate` | `src/stdx/net/tls/common/tls_common.cj:51:5` |
| 46 | 0 | `TlsHandshakeResult.session` | `src/stdx/net/tls/common/tls_common.cj:52:5` |
| 47 | 0 | `TlsHandshakeResult.alpnProtocol` | `src/stdx/net/tls/common/tls_common.cj:53:5` |
| 48 | 0 | `TlsHandshakeResult.serverName` | `src/stdx/net/tls/common/tls_common.cj:54:5` |
| 49 | 0 | `TlsSocketState.close` | `src/stdx/net/tls/tls_socket_state.cj:18:12` |
| 50 | 0 | `Serializable.serialize` | `src/stdx/serialization/serialization/serializable.cj:49:5` |

## cjcj-tools · L0 决策点最多的 50 个符号

| 排名 | 决策点 | 符号 | 源文件与行列 |
|---:|---:|---|---|
| 1 | 0 | `ConfigObject.isOptional` | `packages/cjpm/src/config/cjmp.cj:498:12` |
| 2 | 0 | `ConfigObject.typename` | `packages/cjpm/src/config/cjmp.cj:499:12` |
| 3 | 0 | `ErasedTask.compute` | `packages/cjpm/src/implement/build_parallel.cj:1157:15` |
| 4 | 0 | `ErasedTask.cleanCompute` | `packages/cjpm/src/implement/build_parallel.cj:1158:15` |
| 5 | 0 | `ErasedTask.asDataModel` | `packages/cjpm/src/implement/build_parallel.cj:1159:15` |
| 6 | 0 | `ErasedTask.tryComputedHash` | `packages/cjpm/src/implement/build_parallel.cj:1160:15` |
| 7 | 0 | `ErasedTask.computedHash` | `packages/cjpm/src/implement/build_parallel.cj:1161:15` |
| 8 | 0 | `ErasedTask.readValidCachedValue` | `packages/cjpm/src/implement/build_parallel.cj:1162:15` |
| 9 | 0 | `IncData.incHash` | `packages/cjpm/src/implement/build_parallel.cj:2392:5` |
| 10 | 0 | `SerializableIncData.incHash` | `packages/cjpm/src/implement/build_parallel.cj:2399:5` |
| 11 | 0 | `open` | `packages/cjpm/src/implement/jobserver.cj:62:5` |
