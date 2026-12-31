# 形式化验证发现台账

本文档汇总 `cjcj-formal` 形式化验证发现的真实缺陷，按状态分为「已合入 `v0.0.9` 修复」与「`v0.0.10` 待修非阻塞观察项」。非阻塞项在验证器中以 `[FIND]` 输出，不阻断当前门禁。

---

## A. 已合入 `v0.0.9` 修复（均已验证转绿）

| 套件 / 模型 | 位置 | 违背不变量 | 修复提交 | 缺陷摘要 |
|---|---|---|---|---|
| `tla/existing` / `PackageInitPurge` | `package_init.cj` | `NoStrandedSleeper` | `cjcj-runtime@c7c74817` | `purge` 清零 futex 字而未递增序列号，等待线程可能永久滞留。 |
| `tla/zgc` / `ZgcLocalRegion` | `z_mcc_local.cj`（F1–F4） | `LiveRefsVisible` / `NoStaleFrameRead` / `NoDroppedFinalizer` / `NoStrandedFrame` | `cjcj-runtime@e319d3de` | 跨层本地根归属错误、终结器扩容帧指针失效、晚注册终结器漏跑、异常展开滞留内层帧。 |
| `tla/sched_loader` / `LoaderDlopenUnload` | `dynamic_loader.cj`（F1–F3） | `NoBindToClosingEntry` / `NoChildUnmapDuringSnapshot` / `NoLeakedHandle` | `cjcj-runtime@e319d3de` | 复用 `CLOSING` 目录槽位、子包所属库未固定、并发 `dlopen` 重复句柄泄漏。 |
| `tla/wasm_tls` / `TlsSessionWatchdog` | `stdx/net/tls/sessions.cj` | `NoPrematureEviction` | `cangjie-stdx@47d317e6` | 无锁 `queue.peek()` 与 `tryRemove()` 存在 8 步 TOCTOU 竞态，可能误删未过期会话。 |
| `tla/rt_zgc_remset` + `zgc_alloc_mark` + `sync_timer` + `eh_signal` + `rt_sched_mem` + `rt_loader_api` | `cjcj-runtime` 多模块 | `NoMissedRemsetRef` / `StarvingHandoff` / `CancelledNeverFires` / `PreemptNotLost` / `ShutdownDrains` | `cjcj-runtime@1e9787ce` | 分代 ZGC 跨 3 周期 Epoch 漏记 remset、堆转储缺锁、饥饿交接被抢占、周期定时器停不掉、异常展开/栈溢出保护页/满页回收与 M:N 关闭排空。 |
| `tla/rt_abi_sys` + `cbmc/binary_parsers` | `cjcj-runtime`（ELF/Mach-O/PE/StackMap/PIC） | `NoOffsetWrap` / `StrictProgress` / `InBoundsRead` | `cjcj-runtime@97dd1a00` | 修复二进制解析边界/溢出守卫、ABI 诊断路径及 ohos-x86_64 PIC 重定位。 |
| `llvm_smt/compiler_codegen_wasm` + `tla/compiler_pipeline` + `compiler_front_cjo` + `compiler_tools` | `BaseMangler.cj` / `ChirToWasm.cj` / `FrontendTool.cj` / `CjoVerifier.cj` / `InvokeUtil.cj` | `MangleInjective` / `NoStaleArtifactReuse` / `BoundedTableVerification` / `NoLeakedMacroHandle` | `cjcj@22ab17cb` | 消除 FNV-1a 文件哈希碰撞与包名冲突、`wasmemit` `TYPE_VARRAY` 步长对齐、原子提交 `.cachedast.pending`、CJO 校验复杂度上限与宏库句柄释放。 |
| `llvm_smt/compiler_chir_opt` + `compiler_sema_deep` + `compiler_codegen_deep` | `ArenaCGCFunctionType.cj` / `InterfaceExtensionDef.cj` / CHIR & Sema | `SysVPairExact` / `BoolCoerceI8` / `ExtensionDefInjective` | `cjcj@e077244b`（集成于 `62486948`） | 修复 SysV 16B `Expand` 低半字对齐截断、孤立 `Bool` 叶子按 `i8` 传递、扩展定义全局符号改用 `\|ed\|` 消除 `_ed_` 键冲突，以及 CHIR/Sema 发现项。 |
| `tla/stdlib_concurrent` | `concurrent_hash_map.cj` / `reentrant_read_write_mutex.cj` | `SizeNonNegative` / `IsEmptySound` | `cangjie-runtime@87eeeb97` | 在释放 stripe 锁前更新 `counts[]` 消除瞬态负计数/误空；`writeOwner` 初始化为 `NO_THREAD(-1)`。 |
| `llvm_smt/stdlib_core_math` + `tla/stdlib_io_ref` + `cbmc/stdlib_io_fs` | `duration.cj` / `buffered_*` / Unix `fs` FFI / Wasm32 `env` | `DurationExactBoundary` / `FloatGuardOrder` / `FsBoundsSafe` | `cangjie-runtime@114939eb` | `Duration.+`/`-` 纳入进位/借位、`Duration.*`/`/` 先校验 `NaN`/`0.0` 再早退、Unix `fs` FFI 边界、缓冲流游标及 Wasm32 `env` inout CString 修复。 |
| `tla/http2_stdx` | `http_client2_0.cj` / `coroutine_pool.cj` | `NoSpuriousFlowError` / `NoCircularWait` / `NoLostTask` | `cangjie-stdx@1d65f0de` | HTTP/2 客户端前置扣减流控窗口、非阻塞多流调度、协程池关闭原子复查与异常兜底。 |
| `tla/stdx_http1` + `stdx_protocols` + `stdx_actors_encoding` + `cbmc/ext_ffi` + `cbmc/stdx_crypto` + `cbmc/stdlib_io_fs` | HTTP/1.1、HPACK、WebSocket、`keys.c`、`der_cert.c`、`zlib`/`tar`/ActorFuture | `NoSmuggling` / `OversizedPasswordRejected` / `SecretCleansed` / `NoNullBodyOk` | `cangjie-stdx@6fdc0db8` | 修复 HTTP/1.1 keep-alive/chunked、HPACK 1–4、WebSocket 1–3、`DYN_CjPemPasswordCb` 超长口令返回 `-1`、`keys.c` 5 项内存/清零/长度回绕、X.509/Tar/Zlib FFI 及 ActorFuture 缺陷。 |
| `tla/compiler_tools` + `tla/cjpm_resolver` | `cjcj-tools` `Framing.cj` / `cjpm` resolver | `ResyncToNextFrame` / `AtomicRollback` / `AcyclicGraph` | `cjcj-tools@e48eb1be`、`cjcj-tools@3ae7f9fd` | LSP 畸形头字节级重同步；修复 CJPM 依赖求解回滚、二进制依赖环、并发扫描与图遍历缺陷。 |

---

## B. 待修清单（`v0.0.10` 非阻塞观察项）

### 1. `cjcj-runtime`
- **基础并发/GC/网络残留（Wave 1–10）**：`ZgcLocalRegion` F5、`ZgcSafepointHandshake` F6、`IoUringSubmission` U1、`WindowsIocpClose` W1、`WasmJspiSuspendEh` F1/F2、`TypeInfoCacheUnload` 条件固定约束。
- **协程栈与保护页（`tla/rt_stack_darwin_abi`）**：非池化无保护栈处理 `StackOverflowError` 仅余 4 KiB 余量（FIND-1）；解除保护页期间缺硬下界（FIND-2）；8 MiB 复用栈未回缩（FIND-3）；无效 `CJCJ_COSTACK_KB` 遮蔽合法 `cjStackSize`（FIND-6）；`CJCJ_STACK_GUARD=1` 缺 `size > reserved` 守卫（FIND-7）。
- **多后端网络轮询（`tla/rt_net_all_backends`）**：`schdfd.cj:564-571` 超时等待消费就绪后丢弃导致唤醒遗漏（F1）；`sock_core.cj` 非阻塞路径缺 `EAGAIN` 区分（F2）；socket 句柄未含代次号（F3）；`SocketBuffer` 引用计数位于待解除映射页内（F4）；`netSockListen` 忽略 `netSchdfdNetpollAdd` 失败（F5）；poller `DEL` 失败泄漏描述符（F6）。
- **动态库加载与卸载（`tla/rt_loader_darwin_macho_pe`）**：宿主镜像别名卸载可误清在役宿主 `TypeInfo`（F1，高）；并发重载与卸载竞态可丢弃 `TypeInfo`（F2，中）；进程退出期间卸载留下失效映射引用（F3，中）；Darwin/Windows 无效头静默成功（F4）；仅按文件名基名去重（F5）；Mach-O 头仅检首尾字节（F6）。
- **信号与异常展开（`tla/rt_eh_signal_unwind_all`）**：包初始化吞掉 `StackOverflowError` 后栈保护页未重装（F1）；Win64 栈回溯帧锚点偏移有误（F2）；构造隐式异常期间在途异常未入根（F3）；`ehRecordThrow` 无法匹配带类型 `catch`（F4）；`eh_lsda.cj` SLEB128 接受越界第 10 字节（F5）且未跳过编码的 `LPStart`（F6）。
- **ZGC 搬迁与页分配（`tla/rt_zgc_reloc_watermark` + `tla/rt_zgc_mem_page_alloc`）**：停顿期内绑定堆会导致注册表锁失衡（FIND-1，潜在）；不匹配数组释放可令固定计数下溢（FIND-2，潜在）；固定中等对象按 32 MiB 整页分配导致小堆 OOM（`z_mcc_alloc.cj` F1）、`zMccNewPinnedObject` 缺 `h == 0` 守卫（F2）、`zReserveNewLocked` 未合并紧邻 `VIRTUAL_TOP` 的空闲区间与尾部未用区（F8），以及 `zUncommitLocked`/`zPageSizeFor`/`zMutatorAlloc`/`zTlabLiveExtendedEnd` 潜在无符号回绕（F3–F6）。
- **同步原语与安全区（`tla/rt_sync_futex_monitor`）**：`syncFutureWait` 未饱和加法在 `@OverflowWrapping` 下截止回绕（FIND-1）；Win64 `sysNanosleep` 截断为 `UInt32` 令 ~49.71 天变成 `Sleep(INFINITE)` 或 `Sleep(0)`（FIND-2）；Windows `WaitOnAddress` 截断超时导致条件变量提前退出（FIND-3）；`syncLeaveSaferegion` 在 Dekker STW 门控前调用 `leaveHook`（FIND-4）且外层路径缺 `depth > 0` 守卫（FIND-5）；`syncLiveMultiMonitorWait` OOM 后未判空 `LQ_WAIT_NATIVE`（FIND-6）；`syncLiveMutexInit` 未清零 `LM_STATE`（FIND-7）；`osAddrWaitTimed32` 负秒正纳秒 PAL 行为跨平台不一致（FIND-8）；等待者计数缺溢出守卫（FIND-9）。
- **M:N 调度器与定时器（`tla/rt_sched_worksteal_timer`）**：绑定 OS 线程 `SyscallExit` 误入非绑定空闲线程表导致死锁与空闲表损坏（FIND-1）；`dispatchSlot`/`returnFromTask` 抢占字段偏移读错令独立 M:N 协作/关闭抢占失效（FIND-2）；`SCHD_TYPE_FOREIGN`/`EXCLUSIVE` 线程调用 `schedLiveTimerSleep`/`schedSocketPollWait` 触发自死锁（FIND-3）；`timerTriggerProc` 周期定时器队头饥饿与 `TIMER_MODIFYING` 异常中止（FIND-4）；`schedTrampMraw` 与独占执行器违背 `CJT_FLAG_AWAITING_FIRST` 状态不变量（FIND-5）。

### 2. `cjcj` 编译器
- **Sema 局部模态与 Option Niche（`llvm_smt/compiler_sema_modal_niche`）**：`LocalModeAnalysis.cj:499` `CheckStore` 遗漏向 `?I` 接口槽装箱的逃逸检查（F1）；局部结构体装箱至 `?I` 退化为堆分配（`AutoBoxing.cj:118`，F2）。
- **Sema 泛型型变与别名（`llvm_smt/compiler_sema_generics_variance` + `compiler_sema_generics_types`）**：重写可返回 `(T, T)` 替代父类 `(I, I)` 且无装箱（`TypeManager.cj:3967`，F1/F2）；`f(Option<Base>)` 误判重写 `f(Option<Derived>)`（`TypeManager.cj:2283`，F3）；无环类型别名组合可导致展开挂起（`TypeManager.cj:3854`，F4）。
- **Sema 重载与类型推断（`llvm_smt/compiler_sema_overload_inference`）**：`TypeCheckCall.cj:1742` 合法调用同时淘汰全部候选（F1）；`LocalTypeArgumentSynthesis.cj:1299` 多个不可比解按顺序取末项（F2）；`LocalTypeArgumentSynthesis.cj:1015` 分支元素之后的元组元素推断失败（F3）。
- **CodeGen ABI 与 Wasm（`llvm_smt/compiler_codegen_aarch64_win64` + `compiler_codegen_gc_eh` + `compiler_wasm_eh_jspi`）**：`ArenaCGCFunctionType.cj:89` x86-64 SysV 仅对 `Bool` 标注 `signext/zeroext`，而 Clang 对 `Int8/16`/`UInt8/16` 依赖调用方扩展（F1）；`aarch64-w64-mingw32` 落入 SysV 分支而非 AAPCS64（F2）；零长 `VArray` 成员被跳过导致 HFA 判定与 Clang 不一致（F3）；`TryCreateGenericStore` 死分支；Wasm JSPI 嵌套纤程上下文切换边界。
- **CJO FlatBuffers 与宏/驱动（`llvm_smt/compiler_cjo_flatbuffers_abi` + `compiler_cjo_macro_meta` + `tla/compiler_driver_incr_graph`）**：`CjoVerifier.cj` 布局截断短于写入器发射的 `Decl` 20–21 / `Func` 8 / `Reference` 5 / `Binary` 1 / `Try` 2–4 槽位（F1）；`GetFormatExprByIndex` 缺上界（F2）；`SetTypeTy` 加载参数早于缓存，畸形非泛型自引用类型无界递归（F3）；`LoadPos` 索引 `allFileIds` 未校验（F4）；`INTERNAL`/`PRIVATE` 共享线值 `2`（F5）；表预算未计字符串向量（F10）；`OptionAction.cj` 对 `android22` 打印错误仍返回 `true`、`aarch64-apple-darwin-bogus` 静默忽略第 4 段、`wasm32-js` 无法 CLI 往返；宏协议 `unescapeField` 非逆与空串列表歧义。
- **符号修饰、`@When`、AST、初始化与 vtable/x86-64（`tla/compiler_mangle_when_ast` + `compiler_codegen_x86_64_barrier` + `compiler_sema_init_vis_extend` + `compiler_runtime_vtable_apply`）**：`MangleUtils` base62 低位优先编码与 `DemangleManglingNumber` 反序不一致、`DemanglePackageName("at")` 越界读取末尾、`VArray` 大小超 `Int32` 经 `Stoi` 发生碰撞；`DiagnosticEngine` `Range.==` 忽略 `fileID` 而 `hashCode` 包含 `fileID`、`Searcher.PosAsc` 在混合普通/cjmp 文件间构成比较环；`CloneInvalidExpr`/`CloneType`/`CloneIfAvailableExpr` 分别丢失恢复范围末端、显式 `Type.modal` 与 lambda 源码位置；x86-64 屏障/ABI、初始化/可见性/孤儿扩展与 `rt_apply` 分发边界观察项。

### 3. `cjcj-llvm`
- **后端元数据与命名（`llvm_smt/llvm_cj_backend_passes`）**：`CJMetadata.cpp:621,742` ELF 逐字名函数（`"\01..."`）发出返回轮询但缺失 `CJFuncFlagReturnPoll` 标志；`CJMetadata.cpp:497` Mach-O 逐字名丢失栈回溯字符串，且 `"\01xplain"` 错误查得无关函数 `@plain` 的调试信息与 `cj_stack_trace_omit`。

### 4. `cangjie-runtime`（stdlib）
- **Native C 进程、网络、正则与时间（`cbmc/stdlib_posix_net_proc_c` + `cbmc/stdlib_native_c` + `cbmc/stdlib_remaining_c`）**：`process_ffi_unix.c:1091` `strdup` 未判空导致环境变量截断与后续项泄漏；`GetErrMessage(errno)` 覆写 `errno`；无 `close_range` 路径清扫 FD 时未跳过 `keepFd`；`CJ_OS_FileWrite` 将 `EINTR` 判为写失败；`process_impl_linux.c:130` 内存不足误判为 EOF、空环境项提前截断；`regex_match.c` 堆限耗尽未报错与错误消息未初始化、`socket_buffer.c` 大数组拷贝边界、`time_common.c` 末项时区漏检、名称缺 NUL 终止、`src[0] << 24` 有符号左移、偏移有符号溢出与 `fread` 错误混同短读；`strtod("")`、代理码点编码与 `string_strstr.c` 边界溢出。
- **字符串/正则/数值/集合/格式化/并发（`tla/stdlib_*`）**：`string_common.cj:863,879` `lazySplit` 单结果路径未剥除分隔符；`regex.cj:179` / `regex_match.c:939` `Matcher.allCount` 未校验区段上界、`matcher.cj:165` `replace` 越过区段；`big_int.cj:1409,1862` 高位 limb 判定与极大负数字节编解码反转；`tree_map.cj` 替换触发分裂时未递增 `modCount`；`StringBuilder` 极大容量扩容与 `math` 常量表精度观察；`SqlPoolTxLifecycle` / `argopt` / `unittest` 生命周期边界；`NetSocketLifecycle`、`ProcessLifecycle`、`reflect` `Any` 超接口自环。

### 5. `cangjie-stdx`
- **Native C TLS / Tar / Zlib / X.509（`cbmc/stdx_tls_ciphers_bio_c` + `cbmc/stdx_crypto_compress_c` + `cbmc/stdx_fuzz_net_c`）**：`tar_native_unix.c:246,319-338` `chmod`/`stat`/`utime` 跟随符号链接（与 `lstat`/`lchown` 不一致）且 `utime` 截断纳秒、`getpwuid`/`getgrgid` 返回静态缓冲区存在线程竞态；`der_cert.c:435-441` 仅含未知 OID 的 EKU 证书退化为无限制、OOM 静默返回空 SAN；`ciphers.c:74-76` `SSL_CTX_get_ciphers` 返回 `NULL` 时泄漏 `SSL_CTX`；`tls_bio.c:277` 超过 2 GiB 位置截断、`alpn.c:135-139` 清槽前释放列表、`sessions.c:128` 忽略 `SSL_SESSION_up_ref` 失败；`zlib.c` 残留空指针/悬停缓冲潜在项。
- **HTTP / WebSocket / Cookie / Tar / Zlib / Digest / Actor / TLS / Logger 状态机（`tla/stdx_*`）**：`http_client2_0.cj` 后续 `SETTINGS` 省略 `MAX_CONCURRENT_STREAMS` 重置对端上限为 1000、拒绝 RFC 9113 要求忽略的未知设置项、客户端收 `DATA` 扣减 `UInt32` 窗口缺余量校验；`stream_server2_0.cj` 推送响应含 `END_STREAM` 滞留 `HalfClosedRemote`；`frame.cj` `WINDOW_UPDATE` 计入保留位及错误码混用 `PROTOCOL_ERROR`；`http_handler.cj` Multipart 重填覆写未返回负载切片、单字节重填令 `checkBoundaryEnd` 读取 `curRead` 之外的陈旧字节、行内边界截断负载与 `Content-Type`/`Content-Disposition` 大小写及引号解析偏差；HTTP/1.1 与 WebSocket 分帧/头解析及 Digest 流状态机边界观察；`tar_header_buffer.cj:102` 非零头遇全零校验和误判 EOF、`tar_reader.cj` PAX 不完整长度静默丢弃与全局 PAX 替换字节计数偏大、`ustar_tar_entry.cj:43` 前缀切片范围错误、`parse.cj:174` 时间戳接受双小数点；`zlib_stream.cj` 空输入/未写关闭跳过 `Finish` 丢失空 gzip 成员；`sessions.cj` 显式移除后复用键遭旧 FIFO/过期项误删；`alpn.cj` 允许空协议名与超 65535 字节列表；`text_logger.cj` 允许首个无名对象值；`stdx_log_serialization_effect` / `stdx_syntax_intern_crypto` / `stdx_fuzz_contract_loader` 观察项。

### 6. `cjcj-tools`
- `LspDocumentSync` 强契约观察；`tools_cjpm_lsp_deep`（`Worker.cj` 延迟响应在发送前释放互斥锁、`main.cj` 忽略 `$/cancelRequest`、`Semantics.cj` 裸 CR 行号不匹配及并发任务/关闭路径清理竞态）；`tools_cjlint_cjfmt` 与 `tools_fmt_lint_cov_prof`（块注释装饰星号二遍收敛、全角冒号绕过规则过滤、排除路径子串误匹配及 `cjfmt`/`cjlint`/`cjcov`/`cjprof` 19 项边界观察）；`tools_prof_trace_compat`（前导下划线键碰撞、重复采样覆盖、`2^32` 截断与默认参数兼容性掩盖）。
