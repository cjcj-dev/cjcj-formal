# cjcj-formal

`cjcj-formal` 是面向 `cjcj-dev` 生态（`cjcj`、`cjcj-runtime`、`cangjie-runtime`、`cangjie-stdx`、`cjcj-tools`、`cjcj-llvm`）的统一形式化验证套件。每条正向安全/活性不变量证明均配对显式反例对照（Negative Control）与见证动作可达性检查，确保缺陷变体必然触发对应性质违背，避免验证空过。

## 覆盖率与验证规模

通过 [scripts/coverage_report.py](scripts/coverage_report.py) 自动统计并以 `--min-rt-pkg-pct 100 --min-compiler-pkg-pct 100` 作为 CI 硬门禁：

- **TLA+ 并发与状态机规约**：`65` 个（配 `36` 个零依赖 Python 穷举 BFS 验证器 + 真实 `tlc2.TLC` 全量校验）
- **CBMC 源码直连验证桩**：`33` 个（9 组：`cbmc/harnesses/` 5 个、`cbmc/ext/` 5 个、`cbmc/ext_ffi/` 4 个、`cbmc/binary_parsers/` 4 个、`cbmc/stdlib_io_fs/` 3 个、`cbmc/stdx_crypto/` 3 个、`cbmc/stdlib_native_c/` 3 个、`cbmc/stdx_fuzz_net_c/` 3 个、`cbmc/stdx_tls_impl_c/` 3 个，均跑通 GCC/Clang ASan+UBSan 与真实 CBMC 6.6.0）
- **LLVM IR 与编译器/标准库 SMT 证明**：`14` 组验证器、含 `20` 个 `.ll` 变换用例（支持 `z3`、纯 Python 精确位向量/BDD 求解器与可选 `alive-tv`）
- **跨仓源码锚点**：`58` 份 `anchors.json`，共 `589` 条文件锚点、校验 `3,765` 个关键源码符号
- **`cjcj-runtime` 核心包覆盖**：**`14/14`（100.0%）**（全部 14 个 runtime 包均有深度形式化模型，直接锚定 83/139 个生产源文件（59.7%）、707 个关键符号）
- **`cjcj` 编译器核心包覆盖**：**`17/17`（100.0%）**（全部 17 个核心编译管线包均有深度 TLA+ / SMT 形式化模型，直接锚定 118/741 个生产源文件（15.9%）、667 个关键符号）
- **其余 4 仓直接锚定**：`cangjie-runtime (stdlib)` 93 文件 / 804 符号、`cangjie-stdx` 128 文件 / 911 符号、`cjcj-tools` 44 文件 / 257 符号、`cjcj-llvm` 4 文件 / 36 符号

## 验证套件总览

| 套件 | 目录 | 规模 | 工具链 | 验证目标 |
|---|---|---|---|---|
| **1. TLA+ 并发与协议模型** | `tla/` | 65 个 `.tla`/`.cfg` + 36 个 BFS 验证器 | 纯 Python 穷举 BFS + TLA+ TLC | 覆盖 `cjcj-runtime` 全部并发/内存/GC/调度/网络/异常/Wasm/ABI 子系统、`cjcj` 编译器增量缓存/并行驱动/词法语法/CJO/宏生命周期、`stdlib` 并发集合/IO/对象池/网络/进程/排序/正则/数值/数据库池/反射/随机/单测、`stdx` HTTP/1.1/HTTP/2/HPACK/WebSocket/TLS/Actor/JSON/Tar/效应处理器/日志/序列化/驻留/加密流/Fuzz/契约/动态加载，以及 `cjcj-tools` CJPM 依赖求解、LSP 文档同步、格式化幂等性、静态检查与诊断恢复。 |
| **2. CBMC 有界模型检验** | `cbmc/` | 9 组 / 33 个源码直连验证桩 | GCC/Clang（ASan+UBSan）+ CBMC 6.6.0 | 直接 `#include` 生产 C 源码（或逐行对齐二进制解析器实现），验证内存边界、指针合法性、整数防溢出、分配器域匹配、密码清零、SM4/UTF-8 修复/TLS 证书密钥与 DH/错误路径与有界终止。 |
| **3. LLVM IR 与编译器/标准库 SMT** | `llvm_smt/` | 14 组验证器 / 20 个 `.ll` 用例 | `z3`（自动回退纯 Python 精确位向量/BDD 求解器）+ `llvm-as` + 可选 `alive-tv` | 证明 ZGC 读写屏障、GC 位图与 StackMap、`StateWord` 位域、`Option<RefType>` niche、C ABI `sret`/寄存器扩展、EH `invoke`/landingpad/try-catch-finally 与 GC 写屏障代码生成、词法/语法前端（UTF-8/插值/Pratt 优先级/错误恢复）、CJO 线格式/宏展开/增量依赖元模型、CHIR 常量折叠/范围消去/闭包去虚化、Sema 泛型子类型与单态化、Wasm32 访存宽度、符号修饰单射性，以及标准库 UTF-8/溢出运算/日历与 `Duration` 算术。 |
| **4. 6 仓 ABI 守卫、锚点与覆盖率门禁** | `abi_matrix/`、`scripts/` | 6 仓守卫 + 589 锚点 + 100% 覆盖率门禁 | 纯 Python 3 + 差分矩阵生成器 | 校验 6 仓 ABI 布局与结构不变量、防止模型与源码漂移，并在 CI 强制 `cjcj-runtime` 与 `cjcj` 编译器核心 100% 包覆盖。 |

### 各套件目录明细

**1. TLA+ 并发与协议模型（36 组 / 65 规约）**
- **Runtime（12 组 / 28 规约）**：`tla/existing/`（4 + 3 C 状态机）、`tla/zgc/`（3）、`tla/zgc_alloc_mark/`（2）、`tla/rt_zgc_remset/`（2）、`tla/sched_loader/`（3）、`tla/sync_timer/`（2）、`tla/rt_sched_mem/`（2）、`tla/io_uring_net/`（2）、`tla/eh_signal/`（2）、`tla/rt_loader_api/`（2）、`tla/rt_wasm_gc/`（2）、`tla/rt_abi_sys/`（2）
- **Compiler（3 组 / 6 规约）**：`tla/compiler_pipeline/`（2）、`tla/compiler_front_cjo/`（2）、`tla/compiler_tools/`（2，含 `MacroLibLifecycle` 与 `LspFramingRecovery`）
- **Stdlib（8 组 / 14 规约）**：`tla/stdlib_concurrent/`（3）、`tla/stdlib_collections/`（2）、`tla/stdlib_io_ref/`（2：`ObjectPoolWeakRef`、`BufferedStreamCursor`）、`tla/stdlib_net_process_time/`（2：`NetSocketLifecycle`、`ProcessLifecycle`）、`tla/stdlib_regex_sort/`（2：`SortInvariant`、`RegexMatcher`）、`tla/stdlib_binary_convert_math/`（1：`BigIntDecimalOps`）、`tla/stdlib_overflow_argopt_db/`（1：`SqlPoolTransaction`）、`tla/stdlib_reflect_random_unittest/`（1：`RandomRangeSampling`）
- **Stdx（9 组 / 13 规约）**：`tla/wasm_tls/`（2）、`tla/http2_stdx/`（2）、`tla/stdx_actors_encoding/`（1）、`tla/stdx_protocols/`（2：`HpackDynamicTable`、`WebSocketFrameState`）、`tla/stdx_http1/`（1：`Http1KeepAliveChunked`）、`tla/stdx_encoding_compress/`（2：`JsonParserState`、`TarArchiveState`）、`tla/stdx_log_serialization_effect/`（1：`EffectHandlerStack`）、`tla/stdx_syntax_intern_crypto/`（1：`CryptoStreamState`）、`tla/stdx_fuzz_contract_loader/`（1：`FuzzDataProviderState`）
- **Tools（4 组 / 4 规约）**：`tla/cjpm_resolver/`（1：`CjpmBuildGraph`）、`tla/tools_lsp_lint_fmt/`（1：`LspDocumentSync`）、`tla/tools_cjlint_cjfmt/`（1：`FormatterIdempotence`）、`tla/tools_prof_trace_compat/`（1：`TraceRecoverModel`）

**2. CBMC 源码直连验证桩（9 组 / 33 桩）**
- `cbmc/harnesses/`（5）：`harness_tls_sessions.c`、`harness_json_escape.c`、`harness_sockbuf_refcnt.c`、`harness_tls_provider.c`、`harness_eh_leb128.c`
- `cbmc/ext/`（5）：直连 `utf8_fix.c`、`encoding/json/stream/native/utils.c`、`array_blocking_queue_ffi.c`、`std/net/native/utils.c` 等核心 C FFI 实现
- `cbmc/ext_ffi/`（4）：直连 `stdx/net/tls`（ALPN、Hostname、BIO）与 `stdx/compress/zlib` 原生包装
- `cbmc/binary_parsers/`（4）：`harness_elf_parser.c`、`harness_macho_parser.c`、`harness_pe_parser.c`、`harness_stackmap_demangle.c`（覆盖 `cjcj-runtime` 二进制解析、StackMap 与符号反修饰）
- `cbmc/stdlib_io_fs/`（3）：直连 `std/fs` Unix FFI、`stdx/compress/tar` Unix FFI 与 `stdx/crypto/x509` DER 解析
- `cbmc/stdx_crypto/`（3）：直连 `digest_wasm.c`、`keys.c` 与 `x509_keys_certs.c`
- `cbmc/stdlib_native_c/`（3）：直连 `timezone.c`、`floatparse.c` 与 `string_utf8.c`/`string_strstr.c`
- `cbmc/stdx_fuzz_net_c/`（3）：直连 `crypto_wasm.c`（SM4 与安全随机）、`utf8_fix.c` 与 `ciphers.c`/`versions.c`/`json/stream/native/utils.c`
- `cbmc/stdx_tls_impl_c/`（3）：直连 `tls_keys_certs.c`、`dhparam.c`/`errors.c` 与 `provider_helper.c`

**3. LLVM IR 与编译器/标准库 SMT 证明（14 组 / 20 `.ll` 用例）**
- `llvm_smt/cases/`（4）：`align_zext_vs_sext.ll`、`zgc_read_barrier_mask.ll`、`option_ref_niche.ll`、`overflow_wrapping_hash.ll`
- `llvm_smt/ext/`（4）：`stateword_color_bitfield.ll`、`bounds_check_ult_vs_slt.ll`、`align_roundup_overflow.ll`、`atomic_barrier_ordering.ll`
- `llvm_smt/llvm_passes/`（4）：`cj_barrier_fastpath_refinement.ll`、`cj_struct_gc_bitmap.ll`、`cj_stackmap_location_encoding.ll`、`cj_stack_pointer_live_roots.ll`（锚定 `cjcj-llvm` 四大 GC/StackMap Pass）
- `llvm_smt/compiler_sema_chir/`（2 + 4 组证明）：CHIR 拓扑排序、常量折叠/溢出、Sema 类型替换与 `@When`
- `llvm_smt/compiler_codegen_wasm/`（2 + 4 组证明）：泛型类型参数分发、Wasm32 访存宽度、符号修饰单射性与 `lltext` 转义
- `llvm_smt/compiler_chir_opt/`（2 + 4 组证明）：`chir_algebraic_identities.ll`、`chir_range_bounds_elim.ll` 与 CHIR 优化器不变量
- `llvm_smt/compiler_sema_deep/`：Sema 深度算法（作用域解析、重载决议、循环检测与泛型约束）
- `llvm_smt/compiler_codegen_deep/`（2 + 4 组证明）：`abi_sret_win64_sysv.ll`、`eh_invoke_cleanup_cfg.ll`、SysV/Win64/AArch64 C ABI、EH 支配性、闭包布局与扩展定义键唯一性
- `llvm_smt/compiler_chir_closure_devirt/`：CHIR 整数/转换常量折叠、目标字长守卫、闭包环境与去虚化
- `llvm_smt/compiler_sema_generics_types/`：泛型子类型偏序、重写 Liskov 守卫、类型替换终止性/幂等性与单态化工作表
- `llvm_smt/compiler_cjo_macro_meta/`：CJO FlatBuffers 线格式同构与校验、宏展开拼接/父子上下文/缓存与增量编译依赖传播及提交原子性
- `llvm_smt/compiler_codegen_gc_eh/`：托管引用类型分类、GC 写屏障完备性、AS1 基址传播、模态写守卫、`invoke`/try-catch-finally 降低与 `TypeInfo`/vtable/闭包偏移布局
- `llvm_smt/compiler_frontend_lex_parse/`：词法 UTF-8 扫描/嵌套注释/原始字符串/插值平衡、Pratt 运算符优先级与结合性、泛型 `<` 试探回滚及错误恢复前向进展
- `llvm_smt/stdlib_core_math/`：标准库 UTF-8 扫描/切片/计数、54 项溢出算术策略（`QF_BV` + `QF_LIA`）、`gcd`/`lcm`/`pow`/`sqrt`、格里高利历与 `Duration` 精确算术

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

### A. 已随 `v0.0.9` 修复合入主线（Wave 1–7 全部已验证转绿）

| 套件 / 模型 | 位置与编号 | 违背不变量 | 修复提交 | 缺陷摘要 |
|---|---|---|---|---|
| `tla/existing` / `PackageInitPurge` | `package_init.cj` | `NoStrandedSleeper` | `cjcj-runtime@c7c74817` | `purge` 清零 futex 字而未递增序列号，等待线程可能永久滞留。 |
| `tla/zgc` / `ZgcLocalRegion` | `z_mcc_local.cj`（F1–F4） | `LiveRefsVisible` / `NoStaleFrameRead` / `NoDroppedFinalizer` / `NoStrandedFrame` | `cjcj-runtime@e319d3de` | 跨层本地根归属错误、终结器扩容帧指针失效、晚注册终结器漏跑、异常展开滞留内层帧。 |
| `tla/sched_loader` / `LoaderDlopenUnload` | `dynamic_loader.cj`（F1–F3） | `NoBindToClosingEntry` / `NoChildUnmapDuringSnapshot` / `NoLeakedHandle` | `cjcj-runtime@e319d3de` | 复用 `CLOSING` 目录槽位、子包所属库未固定、并发 `dlopen` 重复句柄泄漏。 |
| `tla/wasm_tls` / `TlsSessionWatchdog` | `stdx/net/tls/sessions.cj` | `NoPrematureEviction` | `cangjie-stdx@47d317e6` | 无锁 `queue.peek()` 与 `tryRemove()` 存在 8 步 TOCTOU 竞态，可能误删未过期会话。 |
| `tla/rt_zgc_remset` + `zgc_alloc_mark` + `sync_timer` + `eh_signal` + `rt_sched_mem` + `rt_loader_api` | `cjcj-runtime` 多模块 | `NoMissedRemsetRef` / `StarvingHandoff` / `CancelledNeverFires` / `PreemptNotLost` / `ShutdownDrains` | `cjcj-runtime@1e9787ce` | 分代 ZGC 跨 3 周期 Epoch 漏记 remset、堆转储缺锁、饥饿交接被抢占、周期定时器停不掉、异常展开/栈溢出保护页/满页回收与 M:N 关闭排空。 |
| `tla/rt_abi_sys` + `cbmc/binary_parsers` | `cjcj-runtime`（ELF/Mach-O/PE/StackMap/PIC） | `NoOffsetWrap` / `StrictProgress` / `InBoundsRead` | `cjcj-runtime@97dd1a00` | 修复 Wave 5A/6 二进制解析边界/溢出守卫、ABI 诊断路径及 ohos-x86_64 PIC 重定位。 |
| `llvm_smt/compiler_codegen_wasm` + `tla/compiler_pipeline` + `compiler_front_cjo` + `compiler_tools` | `BaseMangler.cj` / `ChirToWasm.cj` / `FrontendTool.cj` / `CjoVerifier.cj` / `InvokeUtil.cj` | `MangleInjective` / `NoStaleArtifactReuse` / `BoundedTableVerification` / `NoLeakedMacroHandle` | `cjcj@22ab17cb` | 消除 FNV-1a 文件哈希碰撞与包名冲突、`wasmemit` `TYPE_VARRAY` 步长对齐、原子提交 `.cachedast.pending`、CJO 校验复杂度上限与宏库句柄释放。 |
| `llvm_smt/compiler_chir_opt` + `compiler_sema_deep` + `compiler_codegen_deep` | `ArenaCGCFunctionType.cj` / `InterfaceExtensionDef.cj` / CHIR & Sema | `SysVPairExact` / `BoolCoerceI8` / `ExtensionDefInjective` | `cjcj@e077244b`（集成于 `62486948`） | 修复 SysV 16B `Expand` 对低半字对齐截断（补宽至 `i64`/`double`）、孤立 `Bool` 叶子按 `i8` 传递、扩展定义全局符号改用 `\|ed\|` 消除 `_ed_` 键冲突，以及 CHIR/Sema 深度发现项。 |
| `tla/stdlib_concurrent` | `concurrent_hash_map.cj` / `reentrant_read_write_mutex.cj` | `SizeNonNegative` / `IsEmptySound` | `cangjie-runtime@87eeeb97` | 在释放 stripe 锁前更新 `counts[]` 消除瞬态负计数/误空；`writeOwner` 初始化为 `NO_THREAD(-1)`。 |
| `llvm_smt/stdlib_core_math` + `tla/stdlib_io_ref` + `cbmc/stdlib_io_fs` | `duration.cj` / `buffered_*` / Unix `fs` FFI / Wasm32 `env` | `DurationExactBoundary` / `FloatGuardOrder` / `FsBoundsSafe` | `cangjie-runtime@114939eb` | `Duration.+`/`-` 纳入进位/借位消除合法边界误抛异常、`Duration.*`/`/` 先校验 `NaN`/`0.0` 再早退、Unix `fs` FFI 边界与缓冲流游标缺陷及 Wasm32 `env` inout CString 修复。 |
| `tla/http2_stdx` | `http_client2_0.cj` / `coroutine_pool.cj` | `NoSpuriousFlowError` / `NoCircularWait` / `NoLostTask` | `cangjie-stdx@1d65f0de` | HTTP/2 客户端前置扣减流控窗口、非阻塞多流调度、协程池关闭原子复查与异常兜底。 |
| `tla/stdx_http1` + `stdx_protocols` + `stdx_actors_encoding` + `cbmc/ext_ffi` + `cbmc/stdx_crypto` + `cbmc/stdlib_io_fs` | HTTP/1.1、HPACK、WebSocket、`keys.c`、`der_cert.c`、`zlib`/`tar`/ActorFuture | `NoSmuggling` / `OversizedPasswordRejected` / `SecretCleansed` / `NoNullBodyOk` | `cangjie-stdx@6fdc0db8` | 修复 HTTP/1.1 keep-alive/chunked、HPACK 1–4、WebSocket 1–3、`DYN_CjPemPasswordCb` 超长口令返回 `-1`、`keys.c` 全部 5 项内存/清零/长度回绕缺陷、X.509/Tar/Zlib FFI 及 ActorFuture 缺陷。 |
| `tla/compiler_tools` + `tla/cjpm_resolver` | `cjcj-tools` `Framing.cj` / `cjpm` resolver | `ResyncToNextFrame` / `AtomicRollback` / `AcyclicGraph` | `cjcj-tools@e48eb1be`、`cjcj-tools@3ae7f9fd` | LSP 畸形头字节级重同步；修复 CJPM 依赖求解回滚、二进制依赖环、并发扫描与图遍历缺陷。 |

### B. 保留为条件性 / 规划项的非阻塞观察（`v0.0.10`）

以下各项均作为非阻塞 `[FIND]` 探针纳入持续观测，不影响门禁通过，计划在 `v0.0.10` 跟进：
- **Runtime**：`ZgcLocalRegion` F5、`ZgcSafepointHandshake` F6、`IoUringSubmission` U1、`WindowsIocpClose` W1、`WasmJspiSuspendEh` F1/F2、`TypeInfoCacheUnload` 条件固定约束。
- **Stdlib**：
  - Wave 1–7：`NetSocketLifecycle`（`CloseCancelsSessions`）、`ProcessLifecycle`（`NeverKillStranger` / `NeverReadStranger` / `ReaderGetsAllOutput`）、`RegexMatcher` region `allCount` 边界、`Rune` 与 `String` 土耳其语 `U+0130` 大小写差异、`Duration.getResult` 纳秒截断、`cbmc/stdlib_native_c`（`strtod("")`、代理码点编码与 `string_strstr.c` 边界指针/长度溢出）。
  - Wave 8–10：`BigInt` 极大负数字节编解码反转与除法负零转无符号异常、`Int64`/`BigInt` 精度零填充不一致；`SqlPoolTransaction` 关闭未等待借出连接、活跃事务代理归还及 `argopt` 重复短选项/非 ASCII 重名顺序敏感；`reflect` `Any` 自环超接口与带点泛型封闭包查找、`unittest` 名称过滤空选仍触发套件钩子及清理期次生失败被吞。
- **Stdx**：
  - Wave 1–7：`WebSocket` 重复 Close（WS-4）、`ext_ffi` 残留条件性探针（`AlpnClear`、`hostname`、`BIO_Unmap`）。
  - Wave 8–10：`cbmc/stdx_fuzz_net_c` `ciphers.c:74-76` `SSL_CTX_get_ciphers` 返回 `NULL` 时泄漏 `SSL_CTX`（`FIND_CTX_LEAK`，ASan+CBMC 双复现）；`stdx_log_serialization_effect` 嵌套 `Option` 丢失存在性、`OFF` 级打开日志器仍发记录、JSON 重名键覆盖内置字段；`stdx_syntax_intern_crypto` 并发驻留未命中返回不同代表、容量 1 池误逐最新项、注解标识符宽度越界与摘要 `reset` 丢弃初始化返回值；`stdx_fuzz_contract_loader` `consumeString(1)` 读入 3 字节 ASCII 或在 4 字节 UTF-8 停滞、`unavailable` ELF AUTO 后端跳过 `RTLD_DEFAULT` 探测、`HttpRequest.form` 非首分号段命中表单类型。
- **Compiler**：
  - Wave 1–7：`compiler_sema_generics_types` 泛型/枚举协变与边界观察（F1–F6）。
  - Wave 8–10：`compiler_cjo_macro_meta` 宏文本协议 `unescapeField` 非逆（F1）与单空串列表解码为空（F2）、`GetFormatExprByIndex` 缺上界（F3）、宏重求值无轮次上限（F4）、NUL 字节/跨行 `End` 位置（F5）、同路径重复遍历共享缓存（F6）、进程内与 worker 子消息集合差异（F7）、畸形非泛型自引用类型递归（F8）；`compiler_codegen_gc_eh` `TryCreateGenericStore` 死分支（已确认）及 `IsTypeContainsRef`/`CreateRefStore`/`BOX` 潜在边界（未确认）。
- **Tools**：
  - Wave 1–7：`LspDocumentSync` 强契约观察。
  - Wave 8–10：`tools_cjlint_cjfmt` 块注释装饰星号需二遍收敛、校验守卫无法判注释跨代码移位、`cjlint` 全角冒号绕过规则过滤、未配对忽略标记不对称、排除路径子串误匹配与归一化顺序敏感；`tools_prof_trace_compat` 前导下划线误命中映射键、重复采样键覆盖计数、`2^32` 写入计数截断、递归火焰图子占比超 100% 及构造函数追加默认参数掩盖命名性变更。

## CI 流水线

`.github/workflows/formal.yml`（`ubuntu-latest`，超时 60 分钟）自动检出 `pins.json` 指定的 6 个仓库固定提交，安装 OpenJDK 17、`tla2tools.jar v1.8.0`、CBMC 6.6.0、GCC、Clang、LLVM 与 `python3-z3`，运行 `scripts/verify_all.py --require-tlc --require-cbmc --require-all-repos --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100`，并将验证汇总与完整覆盖率报表发布至 GitHub Actions Step Summary。
