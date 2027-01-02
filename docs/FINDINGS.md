# 形式化验证发现台账

本文档汇总 `cjcj-formal` 形式化验证发现的真实缺陷，按状态分为「已合入 `v0.0.9` 修复」与「`v0.0.10` 剩余非阻塞观察项」。非阻塞项在验证器中以 `[FIND]` 输出，不阻断当前门禁。

---

## A. 已合入 `v0.0.9` 修复（全 6 仓均已验证转绿）

### 1. 按模型列出的修复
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

### 2. 集中修复与定版同步（随 `v0.0.9` 定版全部合入 `master`）
| 仓库 | 目标提交 | 集中修复与定版验证摘要（150+ 项形式化验证缺陷 + 100% 文件覆盖与零侵入 TV） |
|---|---|---|
| `cjcj` | `22479747` | 修复词法 UTF-8 截断越界与 `CheckArraySize`、Sema 泛型/重写/型变/Local Mode 装箱、`CheckNominalDeclAccessLevelValidity` 扩展导出界双向精确化与 NativeFFI、Plugin `Wire.readMap` 强类型校验、CHIR `IsDead`/2-hop 差分界传播与 `ArenaFunctionInline` 阈值、x86-64 SysV 窄整型 `signext`/`zeroext`、`FrontendTool` 保存门控、CJO `LoadPos`/字符串校验、Blood P0 CGU 分级调度与 Wasm 紧凑 Trap 表及惰性运行库发射；达成全仓 **797/797（100%）** 文件锚定、CHIR Alive2 风格 TV 59/59 零误优化与 CHIR→LLVM TV 583 UNSAT。 |
| `cjcj-runtime` | `414c0536` | 统一 ELF 与 Mach-O 汇编词汇（`00_x86_64.cj`、`x86_64.cj`、`aarch64.cj`、`rt_stubs_*.cj`）并引入 `atomics_and_hooks.ll` 经 5 目标 17,928 条 LLVM-MC 降级指令验证；修复 Wasm JSPI `cjw_fiber_resume_unwind` 双栈指针分流、x86-64/Darwin/Win64 安全点蹦床 `leaq` 保护 `RFLAGS`、`rt_mn` 保护页栈底限、`rt_live_api` 并发初始化/清理原子标志、同步原语、M:N 调度器/定时器、动态库卸载竞态、ZGC 页分配/搬迁、io_uring 与信号展开缺陷。 |
| `cangjie-runtime` (`stdlib`) | `931bcd90` | 落地 SwissTable 哈希表与重叠字 `String.==`（经 `spec_stdlib_swisstable_string` 0 缺陷精化验证）；修复 `TreeMap.reduce`、`ArrayList.rangeSlice`/`remove`/`removeIf`、`ArrayDeque.reserve`、`ConcurrentHashMap`、`BigInt.toBytes`/`div`、`Duration`、`StringLazySplitIterator`、`Matcher`、`StringBuilder`、`unstable_sort`、`ReadWriteLockImpl`/`ResourcePool` 及原生 C 缺陷。 |
| `cangjie-stdx` | `653bf585` | 修复 `Option<Option<T>>` 序列化 `DataModelNull(nullDepth)` 嵌套深度保真、`tar_native_unix.c` 防符号链接跟随及线程安全 `getpwuid_r`/`getgrgid_r`、`tls_bio.c`/`zlib.c`/`der_cert.c`/`ciphers.c`/`alpn.c`/`sessions.c` 原生 C 边界、HTTP/2 流控与设置项、Multipart 边界重填、Cookie/Header、Tar/Zlib 流、HTTP/1.1 与 JSON SWAR 路径加固。 |
| `cjcj-tools` | `6578cede` | 修复 `cjpm` 工作区锁/测试成员与依赖并发、`cjlint` 测试质量分析与棘轮基线过滤、`cjcov` `@Test` 注解扫描与分支解析、`cjfmt` 幂等性、`cjprof` ELF 符号区间查找/追踪头及 LSP 取消/工作线程并发缺陷。 |
| `cjcj-llvm` | `15fa2e78` | 修复 `CJMetadata.cpp` ELF/Mach-O 逐字名（`"\01..."`）返回轮询标志与栈回溯调试名查找，以及 ZGC 状态点与后端元数据边界。 |

---

## B. 剩余非阻塞观察项（`v0.0.10` 跟踪）

以下是 `v0.0.9` 验证器以 `[FIND]` 输出的非阻塞观察项，已排除 17 项确认误报的静态告警：

- **`cjcj-runtime`**：`z_mcc_barriers.cj` 过期染色空指针与弱引用 `markBadMask` 自愈、`z_relocate.cj` `aarch64Complement` 潜在路由、`width_ctl.cj`/`sched_live.cj` 扩容恢复与 `schmon` 空闲解臂边界、`rt_live_api.cj` 并发初始化钩子序、`rt_transition.cj` 极大 `cpStackSize` 加法边界。
- **`cjcj` 编译器**：清理误报后剩余的 `[FIND-UNSOUND]`/`[FIND-FP]` 差异项（含词法、C 互操作、常量求值/注解与元编程细节）、Local Mode（`LocalModeAnalysis.cj` 构造/析构 `HALF` 字段存储、`TypeCheckCall.cj` `hasOrdinary` 消歧、`SynchronizedExpr` 模态传播与 `ChirArenaVerifier` 区域平衡）、CHIR/CJO 往返（`ASTLoader.LoadPackageDepInfo` `CJOF` 魔数、并发 `.pending` 写者与单文件缓存命名）、CHIR 优化（`ArenaRangeAnalysis` 异常边策略）、Wasm/JS 代码生成、插件/驱动选项（JSON `\u0009` 解码、`GenerateFrontendOptions` 连接参数与 `--` 分隔符、跨家族目标三元组）、`ArenaCGCFunctionType.cj` SysV `<2 x half>` 潜在分类与 NativeFFI 边界项。
- **`cangjie-runtime` / `cangjie-stdx` / `cjcj-tools`**：`std.process` 超时管道 FD 回收与 `executeWithOutput` `stdin`/`stdout` 双向管道死锁、`BigInt.modOption` 相等模数（`2^2 mod 4`）与 `Decimal` `-2^31` `Int32` 取反溢出、`DateTime` `WW`/`GMT+27`/`yy` 格式化与解析对称性、`std.collection` B-树分裂迭代器失效/`reduce` 根序/`ArrayList` 范围边界与 `ConcurrentHashMap` 回调竞态；`stdx` `TimerWheel` 批内顺序/取消窗口、`URL.parse` 路径先归一化后校验与无 authority `toString`、`Option<Option<T>>` 序列化丢失 `Some(None)`、HTTP/2 `PRIORITY_UPDATE` 帧类型/帧长错误码/填充依赖字节与 Multipart 边界、Actor/日志/语法编解码观察项；`cjcj-tools` `ArtifactGroup`/依赖指纹无序哈希碰撞、`cjpm map` 外部组织前缀剥离及 `cjfmt`/`cjlint` 边界项。
- **Top-L0 深度观察项（各套件 `FINDINGS.md` 附 Z3 见证与精准行号）**：`rt_top_l0_memory_lifecycle`（10 项运行时泛型/解修饰/LSDA/网口观察项）、`stdlib_stdx_tools_top_l0_contracts`（5 项含 `stdx/chir/type.cj` 共享 visited 列表影响元组兄弟元素子类型判定等）、`cjcj_codegen_driver_top_l0`（4 项驱动/代码生成观察项，含 `DriverLLVM.cj` `__.SYMDEF` 前缀豁免原生 ELF 归档成员）、`cjcj_parse_macro_meta_top_l0`（5 项解析/宏观察项，含 `@M()?.x` 宏调用在 `OptionalExpr.baseExpr` 漏收集）；外部 `chir_alive2_tv_v2` 77 函数（165 项精化 + 33 项变异反例）零编译器误优化发现。
- **观察项（各套件 `FINDINGS.md` 附 Z3 见证；锚点已重绑到 `v0.0.9`）**：`rt_top_l0_types_demangling`（5 项）、`stdlib_top_l0_contracts`（6 项，含 `v0.0.9` 泛型前缀扫描把函数箭头 `->` 误当闭合符）、`stdx_tools_top_l0_contracts`（5 项）、`chir_sema_top_l0_guards`（6 项，含 `IsFieldOperator` 漏列部分复合赋值拼写）、`codegen_wasm_top_l0_contracts`（11 项，含 `SplitCallGraph` 亲和放置可超出 `CGU_MAX_WEIGHTED_OPS`）、`browser_reentrancy_and_index_refinement`（19 项跨请求残留状态见证）、`wasm_host_import_abi_contract`（已知缺口如 standaloneWasi 缺 `poll_oneoff`）。`scanRuntimeImportNeeds`、`HomePlan_PlanBlock`、`OptRemarks_GlobalState` 仅存在于 `v0.0.10`，待 `pins.json` 升级后启用。

---

## C. 解码器与文本 IR 校验观察项

| 套件 | 位置 | 输入 | 现象 |
|---|---|---|---|
| `llvm_smt/ast_decoder_contracts` | `cjcj-std@2af43fa6` `libs/std/ast/lex_internal.cj:490` | 字符串字面量 `"\u{8000000000000000}"` | 位数在累加循环结束后才检查，`cangjieLex` 抛出 `OverflowException`，而非 `IllegalArgumentException`。 |
| `llvm_smt/ast_decoder_contracts` | `cjcj-std@2af43fa6` `libs/std/ast/lex_internal.cj:656` | 以 65536 个 `#` 定界的原始字符串 | `UInt16` 转换抛出 `OverflowException`；65535 个可正常解析。 |
| `llvm_smt/chir_opt_contracts` | `cjcj@798f7059` `packages/codegen/src/LLVMTextVerifier.cj:1107` | 在异常目标块中直接使用 `invoke` 的结果 | 非 PHI 使用只按基本块判断支配，未报告错误；LLVM 校验器拒绝同一模块。 |
| `llvm_smt/ast_decoder_contracts` | `cjcj-stdx@8960d75e` `src/stdx/chir/deserialize.cj:263` | `func f(x: Int64): Int64 { x + 1 }` 经 `--emit-chir=opt` 写出的包 | `deserializePackage` 遇到 `VOID` 类型抛出 `IllegalArgumentException`；`raw` 阶段的包可读取。 |
| 变异输入 | `cjcj-stdx@8960d75e` `src/stdx/chir/deserialize.cj:351`、`:1460` 与 `utils.cj:14` | 改写有效包的 1 至 3 个字节 | 抛出 `IllegalArgumentException`、`IndexOutOfBoundsException` 或 `NoneValueException`，而非文档约定的 `CHIRException`；截断输入均正确拒绝。 |
| 随机输入 | `cjcj-stdx@8960d75e` `src/stdx/syntax/offset.cj:28` | `parseText("_.x")` | 抛出内部错误 `IllegalStateException`，而非文档约定的异常；同一表达式位于函数体内时可解析。 |
