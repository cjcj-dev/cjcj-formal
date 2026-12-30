# cjcj-formal

`cjcj-formal` 是面向 `cjcj-dev` 生态（`cjcj`、`cjcj-runtime`、`cangjie-runtime`、`cangjie-stdx`、`cjcj-tools`、`cjcj-llvm`）的统一形式化验证套件。每条正向安全/活性不变量证明均配对显式反例对照（Negative Control）与见证动作可达性检查，确保缺陷变体必然触发对应性质违背，避免验证空过。

## 覆盖率与验证规模

通过 [scripts/coverage_report.py](scripts/coverage_report.py) 自动统计并以 `--min-rt-pkg-pct 100 --min-compiler-pkg-pct 100` 作为 CI 硬门禁：

- **TLA+ 并发与状态机规约**：`39` 个（配 `17` 个零依赖 Python 穷举 BFS 验证器 + 真实 `tlc2.TLC` 全量校验）
- **CBMC 源码直连验证桩**：`10` 个（`cbmc/harnesses/` 5 个 + `cbmc/ext/` 5 个，均跑通 GCC/Clang ASan+UBSan 与真实 CBMC）
- **LLVM IR 与位向量 SMT 证明**：`12` 个 `.ll` 变换用例（`llvm_smt/cases/` 4 个 + `llvm_smt/ext/` 4 个 + `llvm_smt/compiler_sema_chir/` 2 个 + `llvm_smt/compiler_codegen_wasm/` 2 个，均支持 `z3`、纯 Python 精确位向量求解器与 `alive-tv`）
- **跨仓源码锚点**：`22` 份 `anchors.json`，共 `198` 条文件锚点、校验 `1,138` 个关键源码符号
- **`cjcj-runtime` 核心包覆盖**：**`14/14`（100.0%）**（覆盖全部 14 个 runtime 包，直接锚定 62/139 个生产源文件、602 个关键符号）
- **`cjcj` 编译器核心包覆盖**：**`17/17`（100.0%）**（全部 17 个核心编译管线包均有深度 TLA+ / SMT 形式化模型，直接锚定 56/741 个生产源文件、248 个关键符号）

## 验证套件总览

| 套件 | 目录 | 规模 | 工具链 | 验证目标 |
|---|---|---|---|---|
| **1. TLA+ 并发与协议模型** | `tla/` | 39 个 `.tla`/`.cfg` + 17 个 BFS 验证器 | 纯 Python 穷举 BFS + TLA+ TLC | 覆盖 `cjcj-runtime` 全部并发/内存/GC/调度/网络/异常/Wasm 子系统、`cjcj` 编译器增量缓存/并行驱动/词法语法/CJO/宏生命周期、`stdlib` 并发集合与同步原语、`stdx` HTTP/2 与 TLS 会话、以及 `cjcj-tools` LSP 帧恢复。 |
| **2. CBMC 有界模型检验** | `cbmc/`、`cbmc/ext/` | 10 个源码直连验证桩 | GCC/Clang（ASan+UBSan）+ CBMC | 直接 `#include` 生产 C 源码（或逐行对齐实现），验证内存边界、指针合法性、整数防溢出、分配器域匹配及有界终止。 |
| **3. LLVM IR 与编译器 SMT** | `llvm_smt/` | 12 个 `.ll` 用例 + 4 个 SMT 验证器 | `z3`（自动回退纯 Python 精确位向量/BDD 求解器）+ `llvm-as` + 可选 `alive-tv` | 证明 ZGC 读屏障与 `StateWord` 位域、`Option<RefType>` niche、对齐 `zext`/上取整、`RawArray`/`VArray` 无符号越界检查、`CJBarrierLowering` 原子序、CHIR 拓扑排序与常量折叠、Sema 类型替换、Wasm32 访存宽度、符号修饰单射性与 LLVM IR 转义。 |
| **4. 6 仓 ABI 守卫、锚点与覆盖率门禁** | `abi_matrix/`、`scripts/` | 6 仓守卫 + 198 锚点 + 100% 覆盖率门禁 | 纯 Python 3 + 差分矩阵生成器 | 校验 6 仓 ABI 布局与结构不变量、防止模型与源码漂移，并在 CI 强制 `cjcj-runtime` 与 `cjcj` 编译器核心 100% 包覆盖。 |

### 各套件目录明细

**1. TLA+ 并发与协议模型（17 组 / 39 规约）**
- `tla/existing/`（4 规约 + 3 C 状态机）：`PackageInitPurge`、`TimDescGrowPurge`、`WasmReenterMonitor`、`AtomicBufPool`
- `tla/zgc/`（3）：`ZgcRelocateClaim`、`ZgcLocalRegion`、`ZgcSafepointHandshake`
- `tla/zgc_alloc_mark/`（2）：`ZgcPageAllocator`、`ZgcMarkTermination`
- `tla/rt_zgc_remset/`（2）：`ZgcRemsetBarrier`、`ZgcAllocStallCycle`
- `tla/sched_loader/`（3）：`SchedWorkStealingPark`、`LoaderDlopenUnload`、`NetpollerSchdfdClose`
- `tla/sync_timer/`（2）：`SyncPrimitives`、`TimerHeapCancel`
- `tla/rt_sched_mem/`（2）：`WorkDequeChaseLev`、`RtMemLocksArena`
- `tla/io_uring_net/`（2）：`IoUringSubmission`、`WindowsIocpClose`
- `tla/eh_signal/`（2）：`SignalStackGuard`、`ExceptionUnwindRoot`
- `tla/rt_loader_api/`（2）：`TypeInfoCacheUnload`、`RuntimeInitShutdownApi`
- `tla/rt_wasm_gc/`（2）：`WasmGcShadowStack`、`WasmJspiSuspendEh`
- `tla/wasm_tls/`（2）：`WasmExecContextThreads`、`TlsSessionWatchdog`
- `tla/stdlib_concurrent/`（3）：`ConcurrentHashMapResize`、`NonBlockingQueue`、`StdSyncRwLockBarrier`
- `tla/http2_stdx/`（2）：`Http2StreamFlowControl`、`HttpCoroutinePool`
- `tla/compiler_tools/`（2）：`MacroLibLifecycle`、`LspFramingRecovery`
- `tla/compiler_pipeline/`（2）：`IncrementalCacheSoundness`、`ParallelDriverPipeline`
- `tla/compiler_front_cjo/`（2）：`LexParseProgress`、`CjoFlatbuffersImport`

**2. CBMC 源码直连验证桩（2 组 / 10 桩）**
- `cbmc/harnesses/`（5）：`harness_tls_sessions.c`、`harness_json_escape.c`、`harness_sockbuf_refcnt.c`、`harness_tls_provider.c`、`harness_eh_leb128.c`
- `cbmc/ext/`（5）：直连 `utf8_fix.c`、`encoding/json/stream/native/utils.c`、`array_blocking_queue_ffi.c`、`std/net/native/utils.c` 等核心 C FFI 实现

**3. LLVM IR 与编译器 SMT 证明（4 组 / 12 `.ll` 用例）**
- `llvm_smt/cases/`（4）：`align_zext_vs_sext.ll`、`zgc_read_barrier_mask.ll`、`option_ref_niche.ll`、`overflow_wrapping_hash.ll`
- `llvm_smt/ext/`（4）：`stateword_color_bitfield.ll`、`bounds_check_ult_vs_slt.ll`、`align_roundup_overflow.ll`、`atomic_barrier_ordering.ll`
- `llvm_smt/compiler_sema_chir/`（2 + 4 组证明）：`chir_constfold_div_shift.ll`、`chir_checked_arith_wrapping.ll` + CHIR `TopologicalSortStaticGIs` / Sema 子类型替换 / `@When` 条件编译
- `llvm_smt/compiler_codegen_wasm/`（2 + 4 组证明）：`codegen_typearg_dispatch.ll`、`wasm32_ptr_trunc_zext.ll` + Wasm32 访存类型宽度 / 符号修饰单射性 / `lltext` 转义往返

## 本地快速运行

```bash
# 运行全部 4 个套件 + 100% 核心包覆盖率门禁
python3 scripts/verify_all.py \
  --require-all-repos \
  --min-rt-pkg-pct 100 \
  --min-compiler-pkg-pct 100 \
  --rt /path/to/cjcj-runtime \
  --cjcj /path/to/cjcj \
  --stdlib /path/to/cangjie-runtime \
  --stdx /path/to/cangjie-stdx \
  --tools /path/to/cjcj-tools \
  --llvm /path/to/cjcj-llvm

# 单独生成覆盖率报告
python3 scripts/coverage_report.py \
  --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
```

## 已发现的真实缺陷汇总

### A. 已随 `v0.0.9` 修复合入主线（全部已验证转绿）

| 套件 / 模型 | 位置与编号 | 违背不变量 | 修复提交 | 缺陷摘要 |
|---|---|---|---|---|
| `tla/existing` / `PackageInitPurge` | `package_init.cj` | `NoStrandedSleeper` | `cjcj-runtime@c7c74817` | `purge` 清零 futex 字而未递增序列号，等待线程可能永久滞留。 |
| `tla/zgc` / `ZgcLocalRegion` | `z_mcc_local.cj`（F1–F4） | `LiveRefsVisible` / `NoStaleFrameRead` / `NoDroppedFinalizer` / `NoStrandedFrame` | `cjcj-runtime@e319d3de` | 跨层本地根归属错误、终结器扩容帧指针失效、晚注册终结器漏跑、异常展开滞留内层帧。 |
| `tla/sched_loader` / `LoaderDlopenUnload` | `dynamic_loader.cj`（F1–F3） | `NoBindToClosingEntry` / `NoChildUnmapDuringSnapshot` / `NoLeakedHandle` | `cjcj-runtime@e319d3de` | 复用 `CLOSING` 目录槽位、子包所属库未固定、并发 `dlopen` 重复句柄泄漏。 |
| `tla/wasm_tls` / `TlsSessionWatchdog` | `stdx/net/tls/sessions.cj` | `NoPrematureEviction` | `cangjie-stdx@47d317e6` | 无锁 `queue.peek()` 与 `tryRemove()` 存在 8 步 TOCTOU 竞态，可能误删未过期会话。 |
| `tla/rt_zgc_remset` / `ZgcRemsetBarrier` | `z_relocate.cj`（`zRememberPromotedFields`） | `NoMissedRemsetRef` | `cjcj-runtime@1e9787ce` | 分代 ZGC 跨 3 周期 Epoch 别名漏记 old→young remembered set 边。 |
| `tla/zgc_alloc_mark` / `ZgcPageAllocator` | `z_mcc_runtime.cj`（`zMccDumpCJHeapData`） | `NoStaleDescriptorRead` | `cjcj-runtime@1e9787ce` | 堆转储遍历页描述符未持有 `ZH_ALLOC_LOCK`。 |
| `tla/sync_timer` | `sync_primitives.cj`（`SYNC-1`）、`timer_live.cj`（`TIMER-1..2`） | `StarvingHandoff` / `CancelledNeverFires` | `cjcj-runtime@1e9787ce` | 新到线程快路径抢占 `STARVING` 交接许可；周期定时器回调内 `Stop` 未停；`timerResetAt` 遇 `MOVING` 直接失败。 |
| `tla/eh_signal` + `rt_sched_mem` + `rt_loader_api` | `exception_throw.cj` / `eh_api.cj` / `standalone.cj` / `sched_live.cj` / `rt_carrier.cj` / `mmap_arena.cj` / `rt_entrypoints.cj` / `rt_runtime_state.cj` | `PreemptNotLost` / `CursorMonotone` / `DestroyReleasesAllPages` / `AcceptedTaskNotLost` / `ShutdownDrains` | `cjcj-runtime@1e9787ce` | 异常展开单调帧指针、`StackOverflowError` 构造期保护页重装、worker 抢占信号路由、满页回收、溢出队列与 M:N 关闭排空。 |
| `llvm_smt/compiler_codegen_wasm` | `BaseMangler.cj` / `ArenaAST2CHIR.cj`（`FIND-1..2`）、`ChirToWasm.cj` | `MangleInjective` / `VArrayStrideMatch` | `cjcj@22ab17cb` | 32 位 FNV-1a 文件哈希碰撞导致静默调错函数/`-O2` ICE；`acme::std.math` 与 `std.math` 符号冲突；`wasmemit` `TYPE_VARRAY` 步长不一致。 |
| `tla/compiler_pipeline` | `FrontendTool.cj` / `CompilerInstance.cj` / `Driver.cj` / `CompilerPlugins.cj` | `NoStaleArtifactReuse` | `cjcj@22ab17cb` | 改为后端前失效 `.cachedast`、成功后原子提交 `.cachedast.pending`，并保证异常不跳过剩余插件关闭。 |
| `tla/compiler_front_cjo` + `compiler_tools` | `CjoVerifier.cj` / `FlatBufferRuntime.cj` / `InvokeUtil.cj` | `BoundedTableVerification` / `NoLeakedMacroHandle` | `cjcj@22ab17cb` | 去除 `VerifyComplexity` 回绕并设按文件长度限幅的 `maxTables`；宏库注册失败关闭句柄并加锁序列化加载。 |
| `tla/http2_stdx` | `http_client2_0.cj` / `collection_extend.cj` / `coroutine_pool.cj`（`H2-1..3`, `POOL-1..3`） | `NoSpuriousFlowError` / `NoCircularWait` / `NoLostTask` | `cangjie-stdx@1d65f0de` | HTTP/2 客户端前置扣减流控窗口、非阻塞多流调度、锁内更新 `remoteSettings`；协程池关闭原子复查与异常兜底。 |
| `tla/stdlib_concurrent` | `concurrent_hash_map.cj` / `reentrant_read_write_mutex.cj` | `SizeNonNegative` / `IsEmptySound` | `cangjie-runtime@87eeeb97` | 在释放 stripe 锁前更新 `counts[]` 消除瞬态负计数/误空；`writeOwner` 初始化为 `NO_THREAD(-1)`。 |
| `tla/compiler_tools` | `cjcj-tools` `Framing.cj`（`LSP-DESYNC`） | `ResyncToNextFrame` | `cjcj-tools@e48eb1be` | 畸形头拒收后进入字节级 `resync` 扫描至下一合法 `Content-Length` 边界，避免吞丢后续请求。 |

### B. 保留为条件性/规划项的观察（`v0.0.10`）

- `ZgcLocalRegion` F5（跨载体调度器解绑钩子）、`ZgcSafepointHandshake` F6（无生产调用方的 `syncGcPauseBegin`）、`IoUringSubmission` U1（强制开启 `io_uring` 且原生阻塞）、`WindowsIocpClose` W1（条件性 `WSAEMSGSIZE` 观察）、`WasmJspiSuspendEh` F1/F2（候选项）与 `TypeInfoCacheUnload` 条件性调用方固定约束，均保留为非阻塞 `[FIND]` 探针继续在 `v0.0.10` 跟进。

## CI 流水线

`.github/workflows/formal.yml`（`ubuntu-latest`，超时 60 分钟）自动检出 `pins.json` 指定的 6 个仓库固定提交，安装 OpenJDK 17、`tla2tools.jar v1.8.0`、CBMC、GCC、Clang、LLVM 与 `python3-z3`，运行 `scripts/verify_all.py --require-tlc --require-cbmc --require-all-repos --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100`，并将验证汇总与完整覆盖率报表发布至 GitHub Actions Step Summary。
