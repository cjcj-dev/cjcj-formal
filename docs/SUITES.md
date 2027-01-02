# 验证套件完整清单

`scripts/verify_all.py` 注册了 **261 个验证套件**，共 **269 个执行步骤**：142 组 TLA+、全量 TLC、15 组 CBMC（其中 `cbmc:core` 按桩拆成 5 步）、91 组 LLVM/SMT、13 组 VCGen，以及六仓 ABI、源码锚点和覆盖率检查。另有 9 套分析与翻译验证引擎，见 `engines/`。

## 1. TLA+ 并发、状态机与语言规范套件（142 组 / `tla/` 下 154 规约）

### `cjcj-runtime`（33 组 / 44 规约）
| 套件目录 | 规约 / 验证重点 |
|---|---|
| `tla/existing` | `PackageInitPurge`、`RtSyncPrimitives` 等 4 份基础规约与 3 组 C 状态机 |
| `tla/zgc` | `ZgcLocalRegion`、`ZgcSafepointHandshake`、`ZgcBarrierProtocol`（3 规约） |
| `tla/zgc_alloc_mark` | `ZgcPageAllocator`、`ZgcMarkTermination`（2 规约） |
| `tla/rt_zgc_remset` | 分代 ZGC 跨周期 remset 与堆转储锁协议（2 规约） |
| `tla/rt_zgc_reloc_watermark` | `ZgcRelocWatermark`（搬迁/水印/TLAB 竞争，含 9 项反例与 Z3 颜色/转发算术） |
| `tla/rt_zgc_mem_page_alloc` | `ZgcPageAllocator`（ZGC 页分配器容量守恒、合并与虚拟空间边界，含 5 项反例 + Z3） |
| `tla/rt_zgc_relocate_mark_race` | `ZgcRelocateMarkRace`（并发标记/搬迁/转发竞态、REMAPPED 与 remset 跨代一致性 + Z3） |
| `tla/sched_loader` | `LoaderDlopenUnload`、调度工作窃取与停靠（3 规约） |
| `tla/sync_timer` | `SyncPrimitives`、周期定时器取消协议（2 规约） |
| `tla/rt_sync_futex_monitor` | `RtSyncPrimitives`（futex/Monitor/安全区 Dekker 门控、超时截止与 9 项反例 + Z3） |
| `tla/rt_sched_mem` | `SchedWorkStealingPark`、`RtMemLocksArena`（2 规约） |
| `tla/rt_sched_worksteal_timer` | `MnWorkStealTimer`（M:N 工作窃取、绑定 OS 线程、外置执行器与周期定时器 + Z3） |
| `tla/rt_stack_darwin_abi` | `MnStackLifecycle`（协程栈增长/池化/Darwin 16 KiB 页与保护页，含 Z3 布局证明） |
| `tla/io_uring_net` | `IoUringSubmission`、`WindowsIocpClose`（2 规约） |
| `tla/rt_net_all_backends` | `MnNetPollerBackends`（epoll/kqueue/io_uring/IOCP 统一就绪与定时器状态机 + Z3） |
| `tla/eh_signal` | `ExceptionUnwindRoot`、`SignalStackGuard`（2 规约） |
| `tla/rt_eh_signal_unwind_all` | `EhSignalUnwind`（全平台信号/异常展开、N2C 边界与 ULEB128/SLEB128/LSDA Z3 证明） |
| `tla/rt_loader_api` | `RuntimeInitShutdownApi`、`TypeInfoCacheUnload`（2 规约） |
| `tla/rt_loader_darwin_macho_pe` | `DynLibMetadataLifecycle`（ELF/Mach-O/PE 加载卸载并发、GOT 间接单元与格式边界 Z3） |
| `tla/rt_wasm_gc` | Wasm 影子栈与 GC 协同（2 规约） |
| `tla/rt_wasm_jspi_linear_mem` | `RtWasmJspiMem`（Wasm JSPI 纤程挂起/恢复、线性内存边界与多上下文根栈 + Z3） |
| `tla/rt_abi_sys` | `AsmTransitionAbi`、`DarwinKqueueClose`（2 规约） |
| `tla/rt_obj_diag_sys_deep` | `RtObjDiagSys`（对象头/StateWord、诊断采样与系统底层原语深度校验 + Z3） |
| `tla/rt_api_mem_asm_deep` | `RtApiMemAsm`（运行时公开 API、页分配/链表与 5 架构汇编帧对齐/上下文切换 + Z3） |
| `tla/spec_rt_schmon_width_iouring` | `SpecRtSchmonIoUring`（规范双向：`schmon` 空闲解臂、自适应 cgroup/PSI 宽度控制、128B 填充与 `io_uring` 排空/代际安全 + 活性与 Z3） |
| `tla/spec_rt_zgc_barriers_stackmap` | `SpecRtZgcBarriers`（规范双向：ZGC 染色指针屏障、StateWord 位域、并发挂起栈扫描/StackMap 根与无锁转发 CAS + Z3） |
| `tla/rt_remaining_100pct` | `Coordinator`、`Pending`（补齐 `cjcj-runtime` 剩余 22 份生产文件至 **138/138 = 100%** + 96 Z3 证明 + 6 TLC 运行） |
| `tla/rt_top50_l0_symbols` | Top-L0：`cjcj-runtime` 33 个高决策点核心函数的分支级模型（36 正向证明 + 88 拒绝反例） |
| `tla/rt_top_l0_memory_lifecycle` | Top-L0：`cjcj-runtime` 次批 40 个高决策点核心函数分支级模型（40 正向定理 + 80 拒绝反例，覆盖 755 决策点） |
| `tla/rt_top_l0_types_demangling` | Top-L0：`cjcj-runtime` 50 个高决策点函数（50 定理 + 65 反例，5 项见证） |
| `tla/rt_top_l0_loader_scheduler_io` | 运行时 Top-L0 符号模型 |
| `tla/concurrency_bmc` | 有界并发模型，覆盖调度器、GC、同步原语与 Actor（161 对） |
| `tla/deep_zgc_sched_bmc` | 有界并发模型，覆盖 ZGC、调度器、io_uring 与 wasm JS 宿主（189 对） |

### `cjcj` 编译器（24 组 / 26 规约）
| 套件目录 | 规约 / 验证重点 |
|---|---|
| `tla/compiler_pipeline` | `IncrementalCacheSoundness`、`ParallelDriverPipeline`（2 规约） |
| `tla/compiler_front_cjo` | `CjoFlatbuffersImport`、`LexParseProgress`（2 规约） |
| `tla/compiler_tools` | `MacroLibLifecycle`、`LspFramingRecovery`（2 规约，跨 compiler/tools） |
| `tla/compiler_lex_parse_macro_alg` | `LexParseRecovery`（词法/嵌套注释/插值/错误恢复/宏格式化与 Z3） |
| `tla/compiler_lex_parse_deep` | `LexParseModel`（UTF-8 多字节扫描、标识符续字符、原始字符串与 Pratt 深度解析 + Z3） |
| `tla/compiler_driver_incr_graph` | `IncrDepInvalidation`、`PluginPhaseOrder`（增量依赖失效传播、插件阶段位掩码与 glob Z3） |
| `tla/compiler_incr_driver_opt` | `IncrDriverOpt`（增量编译驱动选项、缓存失效、依赖图与命令行参数校验 + Z3） |
| `tla/compiler_frontend_lltext` | `FrontendLltext`（前端 15 阶段编排、插件钩子顺序与 `lltext` 字节/属性/常量打印往返 + Z3） |
| `tla/compiler_ffi_meta_plugin` | `FfiMetaPlugin`（Java/ObjC/ArkTS/WasmJS FFI 类型规则、元转换插件与协议帧编码 + Z3） |
| `tla/compiler_sema_init_vis_extend` | Sema 确定赋值初始化、可见性/`sealed` 继承、孤儿扩展与常量求值 Z3 证明 |
| `tla/compiler_sema_generics_coherence` | `SemaGenericsCoherence`（泛型扩展孤儿规则、重叠检测与类型替换组合一致性 + Z3） |
| `tla/compiler_chir_opt_deep` | `ChirOptDeep`（CHIR 常量折叠、范围传播、内联燃料与支配性深度验证 + Z3） |
| `tla/compiler_chir_translate_wasm` | `ChirTranslateWasm`（CHIR 到 Wasm 翻译、堆对象/异常处理与内存布局 + Z3） |
| `tla/compiler_chir_bchir_eval` | `ChirBchirEval`（BCHIR 字节码求值器、异常帧、常量折叠与编译期求值边界 + Z3） |
| `tla/compiler_codegen_x86_64_barrier` | x86-64 SysV/Win64 C ABI（含 Clang 实时预言机）、GC 读写屏障、TLS 与 EH Z3 证明 |
| `tla/compiler_codegen_aarch64_win64` | `CodegenAarch64Win64`（AArch64/Win64 调用约定、结构体聚合传递与栈帧生成状态机 + Z3） |
| `tla/compiler_runtime_vtable_apply` | 编译器/运行时 vtable 接口分发与 5 架构 `rt_apply` 汇编桩 ABI Z3 证明 |
| `tla/compiler_mangle_when_ast` | `MangleWhenModel`（符号修饰/反修饰、`@When` 15 目标配置、AST 克隆与位置比较 + Z3） |
| `tla/spec_cjcj_local_mode_modal` | `SpecLocalMode`（规范双向：Local Mode `@~local`/`@local!`/`@local?`/`exclave`/`demode` 存储、闭包捕获、重载与 CHIR 区域平衡 + Z3） |
| `tla/spec_cjcj_chir_cjo_roundtrip` | `SpecChirCjoRoundtrip`（规范双向：CHIR CR01 线格式与 `.cjo` FlatBuffers 往返、增量缓存提交/失效原子性 + Z3） |
| `tla/spec_cjcj_chir_opt_devirt_inline` | `SpecChirOptDeep`（规范双向：CHIR 去虚化、内联、常量传播、DCE、RLE 与值域/BCE 异常边优化 + Z3） |
| `tla/spec_cjcj_wasm_js_codegen` | `SpecWasmJsCodegen`（规范双向：Wasm/JS 代码生成、UTF-8 编码、WASI 内存布局、WIT 签名与 P3 组件 + V8 校验与 Z3） |
| `tla/spec_cjcj_plugin_driver_options` | `SpecPluginDriver`（规范双向：编译器插件阶段调度、Wasm 插件主机帧协议、驱动选项与目标三元组解析 + Z3） |
| `tla/spec_chir_llvm_wasm_refinement` | `SpecChirRefinement`（规范双向：Blood P0 CGU 分级调度、CHIR 2-hop 差分界传播与 Wasm 紧凑 Trap 表精化 + Z3） |

### `cjcj` 语言规范双向验证（覆盖 `cangjie_spec` 全 18 章，12 组 / 10 规约）
| 套件目录 | 规约 / 覆盖章节与双向验证重点（Soundness + Completeness） |
|---|---|
| `tla/spec_ch01_bnf_lexical_grammar` | `SpecLexBnf`（Ch01 词法结构与附录 BNF 关键字、字面量后缀、运算符优先级阶梯） |
| `tla/spec_ch02_ch09_types_generics` | `SpecTypesGenerics`（Ch02 类型系统与 Ch09 泛型、子类型、`Any`/`Nothing` 与约束） |
| `tla/spec_ch03_ch04_scope_expr_pat` | `SpecScopeExprPat`（Ch03 作用域/名称遮蔽与 Ch04 表达式、模式匹配及溢出语义） |
| `tla/spec_ch05_ch10_funcs_overloading` | `SpecFuncsOverload`（Ch05 函数与 Ch10 重载决议、特化偏序与默认/命名参数） |
| `tla/spec_ch06_ch07_classes_props_init` | `SpecClassesInit`（Ch06 类与接口、Ch07 属性及构造/确定初始化语义） |
| `tla/spec_ch08_ch11_extend_visibility` | `SpecExtendVis`（Ch08 扩展与 Ch11 包/模块可见性、导出界 `min(ty_vis, iface_vis)` 与孤儿规则） |
| `tla/spec_ch12_ch15_exc_concurrency` | `SpecExcConcurrency`（Ch12 异常/try-with-resources 与 Ch15 并发/原子/同步内存模型） |
| `tla/spec_ch13_interop_c_ffi` | `SpecInteropC`（Ch13 C 互操作、`@C` 结构体/函数、无捕获约束与 `CPointer`/`CString` ABI） |
| `tla/spec_ch14_metaprogramming` | `SpecMetaprogramming`（Ch14 宏展开、Token 引用/插值、属性宏与上下文消息协议） |
| `tla/spec_ch16_ch17_const_eval_anno` | `SpecConstAnno`（Ch16 编译期常量求值与 Ch17 注解目标、参数及校验规则） |
| `tla/spec_ch01_to_ch12_deep_gaps` | Spec Ch01–Ch12 & Ch15 深度缺口（数值/Option/成员/资源/锁/值语义，20 Z3 证明 + 38 反例） |
| `tla/spec_ch13_to_ch17_conformance` | Spec Ch13–Ch17 一致性（FFI/宏/并发/常量/注解，状态机 + Z3 证明与反例） |

### `cjcj-llvm` 后端 Pass（3 组 / 3 规约）
| 套件目录 | 规约 / 验证重点 |
|---|---|
| `tla/llvm_zgc_statepoint_deep` | `LlvmZgcStatepoint`（ZGC 屏障消除、BDV 格、StackMap 槽位对齐与 Spill/Reload 不变量 + Z3） |
| `tla/llvm_cj_struct_gc_meta` | `LlvmCjStructGcMeta`（`CJStructTypeGCInfo` 位图、GC 元数据段与状态点编码 + Z3） |
| `tla/spec_cjcj_llvm_gc_statepoint_abi` | `SpecLlvmAbiGc`（规范双向：5 平台 C ABI 分类含 Clang 实时预言机、GC 状态点派生指针重定位与 Wasm32 位图 + Z3） |

### `cjcj-std` 标准库（32 组 / 33 规约）
| 套件目录 | 规约 / 验证重点 |
|---|---|
| `tla/stdlib_concurrent` | 并发哈希表条带锁、可重入读写锁等（3 规约） |
| `tla/stdlib_sync_atomic_conc` | `StdlibSyncConc`（读写锁/监视器/条件变量/信号量/计时器/线程组并发同步模型 + Z3） |
| `tla/stdlib_collections` | 核心容器结构与迭代器失效（2 规约） |
| `tla/stdlib_swisstable_sync` | `SwissTableHashMap`、`StdSyncPrimitives`（探测链/扩容/同步原语 + Z3） |
| `tla/stdlib_io_ref` | `ObjectPoolWeakRef`、`BufferedStreamCursor`（2 规约） |
| `tla/stdlib_time_io_fs_alg` | `BufferedStreamSeek`（缓冲流 seek/unread、日历代数与 POSIX/Windows 路径归一化 Z3） |
| `tla/stdlib_fs_io_net_proc` | `StdlibFsIoNetProc`（文件系统、缓冲 I/O、网络套接字与子进程状态机深度模型 + Z3） |
| `tla/stdlib_net_process_time` | `NetSocketLifecycle`、`ProcessLifecycle`（2 规约） |
| `tla/stdlib_regex_sort` | `SortInvariant`、`RegexMatcher`（2 规约） |
| `tla/stdlib_utf8_string_sort` | `SortTreeOrder`（TimSort 归并栈、Introsort、B-Tree/AVL 与 UTF-8 字符串切分/重复 Z3） |
| `tla/stdlib_sort_unicode_binary` | `SortUnicodeBinary`（排序稳定性/枢轴、Unicode 13 码点表对照与二进制字节序编解码 + Z3） |
| `tla/stdlib_regex_pool_random` | `ObjectPoolHandoff`、`RegexMatcherProgress`（对象池交接、正则区段进展与 8 种整数范围采样 Z3） |
| `tla/stdlib_binary_convert_math` | `BigIntDecimalOps` 基础模型（1 规约） |
| `tla/stdlib_math_numeric_bigint` | `BigIntDecimalOps` 深度模型（大整数试商修正、浮点 10^k 幂表与数值边界 Z3） |
| `tla/stdlib_overflow_argopt_db` | `SqlPoolTransaction`（连接池事务与溢出/参数解析，1 规约） |
| `tla/stdlib_sql_argopt_unittest` | `SqlPoolTxLifecycle`（SQL 连接池事务生命周期、`argopt` 参数解析与单元测试工作流 + Z3） |
| `tla/stdlib_deque_list_tree` | `DequeListTreeOps`（`ArrayDeque`/`LinkedList`/`TreeMap` 环形扩容、节点重平衡与 `modCount` + Z3） |
| `tla/stdlib_format_math_sb` | `StringBuilderFormat`（`StringBuilder` 扩容、`format` 宽度精度与 `math` 常量表 + Z3） |
| `tla/stdlib_reflect_random_unittest` | `RandomRangeSampling`（反射、随机采样与单元测试钩子，1 规约） |
| `tla/stdlib_convert_reflect_rt` | `ConvertReflectRt`（数值字符串转换、反射元数据与运行时桥接深度验证 + Z3） |
| `tla/spec_stdlib_net_io_fs_process` | `SpecStdlibNetIoFs`（规范双向：`std.net`/`io`/`fs`/`process` 缓冲流游标、符号链接环路与子进程管道回收 + Z3） |
| `tla/spec_stdlib_math_convert_regex` | `SpecStdlibMathConvRegex`（规范双向：`BigInt`/`Decimal`/`convert` 651 项 5^q 幂表、原生浮点/PCRE2 差分与 251 对双向 Z3） |
| `tla/spec_stdlib_time_sort_sync_pool` | `SpecStdlibTimeSortSync`（规范双向：`time` 400 年历法、`TimSort`/`IntroSort`、同步原语与 `ObjectPool` CAS + 205 项 Z3） |
| `tla/spec_stdlib_collections_deep` | `SpecStdlibCollections`（规范双向：`TreeMap`/`TreeSet` 6 阶 B-树、`ArrayList`/`ArrayDeque`/`LinkedList`/`ConcurrentHashMap` 并发与边界 + Z3） |
| `tla/spec_stdlib_swisstable_string` | `SpecStdlibSwissString`（规范双向：SwissTable 哈希表控制字节/扩容/探查链与重叠字 `String.==` 等价精化 + Z3） |
| `tla/stdlib_io_regex_reflect_math` | `std.{io,regex,reflect,unicode,sort,convert,database.sql}` 99 份文件 Z3 证明与反例 |
| `tla/stdlib_remaining_100pct` | `stdlib` 剩余 94 份文件（48 Z3 证明 + 23 闭图 + 23 反例） |
| `tla/stdlib_final_100pct` | `stdlib` 最终 108 份文件封顶 **100%**（55 Z3 证明 + 86 FSM + 31 反例） |
| `tla/stdlib_stdx_tools_top_l0_symbols` | Top-L0：`stdlib`/`stdx`/`tools` 跨三仓 29 个最高决策点符号（90 Z3 证明 + 72 反例，覆盖 2,113 决策点） |
| `tla/stdlib_stdx_tools_top_l0_contracts` | Top-L0：`stdlib`/`stdx`/`tools` 跨三仓次批 40 个高决策点符号（40 Z3 定理 + 40 反例，覆盖 1,327 决策点） |
| `tla/stdlib_top_l0_contracts` | Top-L0：`stdlib` 50 个高决策点符号（50 定理 + 50 反例，6 项见证） |
| `tla/stdx_tools_top_l0_contracts` | Top-L0：`stdx`/`tools` 50 个高决策点符号（50 定理 + 50 反例，5 项见证） |

### `cjcj-stdx`（26 组 / 29 规约）
| 套件目录 | 规约 / 验证重点 |
|---|---|
| `tla/wasm_tls` | `TlsSessionWatchdog` 等 2 规约 |
| `tla/http2_stdx` | `Http2StreamFlowControl`、`HttpCoroutinePool`（2 规约） |
| `tla/stdx_http2_hpack_deep` | `Http2StreamFlowModel`（RFC 9113 流控、HPACK 动态表/整型/Huffman 与 Z3） |
| `tla/stdx_protocols` | `HpackDynamicTable`、`WebSocketFrameState`（2 规约） |
| `tla/stdx_http1` | `Http1KeepAliveChunked`（HTTP/1.1 分块与持久连接，1 规约） |
| `tla/stdx_http1_ws_deep` | `Http1WsProtocol`（HTTP/1.1 分块/头解析、WebSocket 掩码/分帧状态机 + Z3） |
| `tla/stdx_http_cookie_header` | `CookieJarHeaders`（CookieJar 域匹配/过期、HTTP 头日期、表单与 Multipart 流解析 + Z3） |
| `tla/stdx_crypto_digest_mac` | `DigestStreamState`（摘要/HMAC 状态机、常量时间比较与 JSON 数值边界 + Z3） |
| `tla/stdx_actors_encoding` | Actor 邮箱与编码状态（1 规约） |
| `tla/stdx_actors_tls_state` | `ActorFutureMailbox`、`TlsSessionAlpn`（Actor Future 超时、TLS 会话缓存/ALPN/SAN 与日志写入栈 + Z3） |
| `tla/stdx_actors_crypto_tls_x509` | `StdxActorsTlsX509`（Actor 并发调度、TLS 握手状态机与 X.509 证书链校验 + Z3） |
| `tla/stdx_encoding_compress` | `JsonParserState`、`TarArchiveState`（2 规约） |
| `tla/stdx_json_url_ser` | `JsonStreamState`、`UrlNormalizeModel`（流式 JSON、URL 路径规范化与序列化模型 + Z3） |
| `tla/stdx_compress_hex_base64` | `TarZlibStream`（Base64/Hex 双射编解码、Tar 八进制/PAX 与 Zlib 流进展 + Z3） |
| `tla/stdx_log_serialization_effect` | `EffectHandlerStack`（效应处理器栈、日志与序列化，1 规约） |
| `tla/stdx_syntax_intern_crypto` | `CryptoStreamState`（驻留池、语法注解与加密流，1 规约） |
| `tla/stdx_syntax_effect_serial` | `StdxEffectSerial`（效应处理器、序列化 `Option`/`DataModel`、驻留池与 Fuzz 数据提供器 + Z3） |
| `tla/stdx_syntax_aspect_dynload` | `StdxSyntaxAspectDynload`（语法树遍历、切面拦截与动态库加载生命周期 + Z3） |
| `tla/stdx_fuzz_contract_loader` | `FuzzDataProviderState`（Fuzz 输入消费、契约与动态加载，1 规约） |
| `tla/spec_stdx_http_timer_json_swar` | `SpecStdxHttpTimerJson`（规范双向：HTTP/1.1 字节头解析、RFC 9110 日期、三级时间轮与 JSON SWAR 扫描器编译级 C 差分 + Z3） |
| `tla/spec_stdx_url_tar_zlib_ser` | `SpecStdxFormats`（规范双向：URL 路径归一化、Tar/Zlib 流边界与序列化 `Option`/`DataModel` 往返 + Z3） |
| `tla/spec_stdx_http2_hpack_ws` | `SpecStdxHttp2Ws`（规范双向：HTTP/2 帧长与错误码 RFC 9113/9218、HPACK、WebSocket 与 Multipart 边界 + Z3） |
| `tla/spec_stdx_actors_syntax_log` | `SpecStdxActorsSyntaxLog`（规范双向：Actor 邮箱/Future 调度排空、语法树编解码与结构化日志管线 + Z3） |
| `tla/stdx_protocols_codecs_actors` | `stdx` 协议/编解码/Actor 95 份文件（89 Z3 证明 + 14 状态图 + 13 反例） |
| `tla/stdx_remaining_100pct` | `stdx` 剩余 98 份文件（40 Z3 证明 + 11 状态机 + 19 反例） |
| `tla/stdx_final_100pct` | `stdx` 最终 56 份文件封顶 **297/297 = 100%**（11 状态机 + Z3 证明与反例） |

### `cjcj-tools`（12 组 / 10 规约）
| 套件目录 | 规约 / 验证重点 |
|---|---|
| `tla/cjpm_resolver` | `CjpmBuildGraph`（CJPM 依赖解析、环检测、锁文件与增量构建图） |
| `tla/tools_cjpm_lsp_deep` | `CjpmLspConcurrency`（CJPM 并行任务/锁竞争与 LSP 文档取消、工作线程并发协议 + Z3） |
| `tla/tools_cjpm_workspace_lock` | `CjpmWorkspaceLock`（CJPM 工作区成员解析、锁文件一致性与测试成员隔离 + Z3） |
| `tla/tools_lsp_lint_fmt` | `LspDocumentSync`（LSP 文档版本同步、取消与诊断发布） |
| `tla/tools_cjlint_cjfmt` | `FormatterIdempotence`（代码格式化幂等性与静态检查过滤） |
| `tla/tools_prof_trace_compat` | `TraceRecoverModel`（性能剖析追踪恢复与兼容性判定） |
| `tla/tools_fmt_lint_cov_prof` | `ToolsPipelineModel`（`cjfmt`/`cjlint`/`cjcov`/`cjprof` 端到端管线与边界统计 + Z3） |
| `tla/tools_trace_head_compat` | `ToolsTraceHeadCompat`（追踪文件头解析、版本兼容性与多工具边界校验 + Z3） |
| `tla/spec_tools_lsp_cjpm_incremental` | `SpecToolsLspCjpm`（规范双向：LSP 通知锁/代际取消、`cjpm` 并行构建缓存指纹与 `cjpm map` 工作区环检测 + Z3） |
| `tla/spec_tools_cjfmt_cjlint_cov_prof` | `SpecToolsQuality`（规范双向：`cjfmt` 幂等性、`cjlint` 棘轮基线/抑制指令、`cjcov`/`cjprof` 聚合与 `cjtrace-recover` + Z3） |
| `tla/tools_cjpm_lint_fmt_cov_prof` | `cjcj-tools` 95 份文件（47 Z3 证明 + 6 状态机 + 12 反例） |
| `tla/tools_final_100pct` | `cjcj-tools` 最终 100 份文件封顶 **237/237 = 100%**（61 Z3 证明 + 11 状态机 + 39 反例） |

---

## 2. CBMC 源码直连验证桩（15 组 / 47 桩）

| 套件目录 | 桩数 | 验证目标 |
|---|---:|---|
| `cbmc/harnesses` (`cbmc:core_*`) | 5 | `tls_sessions`、`json_escape`、`sockbuf_refcnt`、`tls_provider`、`eh_leb128` |
| `cbmc/ext` | 5 | `utf8_fix.c`、`json/stream/native/utils.c`、`array_blocking_queue_ffi.c`、`std/net/native/utils.c` |
| `cbmc/ext_ffi` | 4 | `stdx/net/tls`（ALPN、Hostname、BIO）与 `stdx/compress/zlib` 原生包装 |
| `cbmc/binary_parsers` | 4 | `elf_parser`、`macho_parser`、`pe_parser`、`stackmap_demangle` |
| `cbmc/stdlib_io_fs` | 3 | `std/fs` Unix FFI、`stdx/compress/tar` Unix FFI、`stdx/crypto/x509` DER 解析 |
| `cbmc/stdx_crypto` | 3 | `digest_wasm.c`、`keys.c`、`x509_keys_certs.c` |
| `cbmc/stdlib_native_c` | 3 | `timezone.c`、`floatparse.c`、`string_utf8.c`/`string_strstr.c` |
| `cbmc/stdx_fuzz_net_c` | 3 | `crypto_wasm.c`（SM4/随机）、`utf8_fix.c`、`ciphers.c`/`versions.c`/`utils.c` |
| `cbmc/stdx_tls_impl_c` | 3 | `tls_keys_certs.c`、`dhparam.c`/`errors.c`、`provider_helper.c` |
| `cbmc/stdx_tls_ciphers_bio_c` | 3 | 直连 `tls_bio.c`、`alpn.c`、`sessions.c`（BIO 映射、ALPN 清理与会话引用计数） |
| `cbmc/stdlib_posix_net_proc_c` | 3 | 直连 `process_ffi_unix.c`、`process_impl_linux.c`、`std/net/native/utils.c`（FD 平衡、参数/环境解析） |
| `cbmc/stdx_crypto_compress_c` | 3 | 直连 `zlib.c`、`tar_native_unix.c`、`der_cert.c`（流指针生命周期、符号链接与 X.509 SAN/EKU） |
| `cbmc/stdlib_remaining_c` | 3 | 直连 `regex_match.c`、`socket_buffer.c`、`time_common.c`（PCRE2 堆限、环形缓冲与时区文件解析） |
| `cbmc/std_ast_macro_host_c` | 1 | 直连 `macro_host_bridge.c` 的 7 个用例（回调表校验、cleaner owner 登记、宿主任务与空宿主回退）；[版本与前提](../cbmc/std_ast_macro_host_c/README.md) |
| `cbmc/cjcj_runtime_c_abi` | 1 | 直连 `cjcj-runtime` C ABI 结构体布局、对象头、`TypeInfo`、`CjFileHeader`、EH/Net PAL（CBMC + ASan/UBSan + Z3） |

---

## 3. LLVM IR 与编译器/标准库/汇编 MC SMT 套件（91 组 / 29 `.ll` 用例）

| 套件目录 | 类别 | 验证目标 |
|---|---|---|
| `llvm_smt/cases` (`llvm_smt:core`) | IR / BitVec | `align_zext_vs_sext`、`zgc_read_barrier_mask`、`option_ref_niche`、`overflow_wrapping_hash`（4 `.ll`） |
| `llvm_smt/ext` | IR / BitVec | `stateword_color_bitfield`、`bounds_check_ult_vs_slt`、`align_roundup_overflow`、`atomic_barrier_ordering`（4 `.ll`） |
| `llvm_smt/llvm_passes` | `cjcj-llvm` | `cj_barrier_fastpath_refinement`、`cj_struct_gc_bitmap`、`cj_stackmap_location_encoding`、`cj_stack_pointer_live_roots`（4 `.ll`） |
| `llvm_smt/llvm_cj_backend_passes` | `cjcj-llvm` | `CJBarrierLowering`、`CJStackPointerInserter`、`CJFrameSymmetryVerifier`、`CJMetadata`、`AArch64/X86/Wasm` 后端 Pass Z3 证明 + `llc` 探针 |
| `llvm_smt/compiler_sema_chir` | Compiler | CHIR 拓扑排序、常量折叠/溢出、Sema 类型替换与 `@When`（2 `.ll` + 4 组证明） |
| `llvm_smt/compiler_codegen_wasm` | Compiler | 泛型类型参数分发、Wasm32 访存宽度、符号修饰单射性与 `lltext` 转义（2 `.ll` + 4 组证明） |
| `llvm_smt/compiler_chir_opt` | Compiler | CHIR 代数化简、范围分析与边界检查消去（2 `.ll` + 4 组证明） |
| `llvm_smt/compiler_sema_deep` | Compiler | 作用域解析、重载决议、循环检测与泛型约束 |
| `llvm_smt/compiler_codegen_deep` | Compiler | SysV/Win64/AArch64 C ABI、EH 支配性、闭包布局与扩展定义键唯一性（2 `.ll` + 4 组证明） |
| `llvm_smt/compiler_chir_closure_devirt` | Compiler | CHIR 常量折叠、目标字长守卫、闭包环境与去虚化 |
| `llvm_smt/compiler_sema_generics_types` | Compiler | 泛型子类型偏序、重写 Liskov 守卫、类型替换终止性/幂等性与单态化工作表 |
| `llvm_smt/compiler_cjo_macro_meta` | Compiler | CJO FlatBuffers 线格式同构与校验、宏展开拼接/上下文/缓存与增量依赖 |
| `llvm_smt/compiler_codegen_gc_eh` | Compiler | 托管引用分类、GC 写屏障完备性、AS1 基址传播、模态写守卫与 `TypeInfo`/vtable 偏移 |
| `llvm_smt/compiler_frontend_lex_parse` | Compiler | UTF-8 扫描、嵌套注释、原始字符串/插值、Pratt 优先级与错误恢复 |
| `llvm_smt/compiler_sema_modal_niche` | Compiler | Local Mode 逃逸与存储检查、`Option` niche 布局与模式匹配完备性 |
| `llvm_smt/compiler_codegen_aarch64_win64` | Compiler | AAPCS64/Darwin/Win64 聚合分类（含 Clang 实时预言机交叉校验）、栈增长元数据与 11 平台配置 |
| `llvm_smt/compiler_chir_bce_inline` | Compiler | CHIR 数组边界消去（BCE）区间不变量、内联替换与异常边保留 |
| `llvm_smt/compiler_sema_generics_variance` | Compiler | 泛型型变、元组/Option 重写协变逆变守卫、多上界与类型别名环检测 |
| `llvm_smt/compiler_wasm_eh_jspi` | Compiler / RT | Wasm EH 异常表、影子栈布局、线性内存守卫与 `WasmJspiRoots.tla` JSPI 纤程挂起/恢复模型 |
| `llvm_smt/compiler_cjo_flatbuffers_abi` | Compiler | `.cjo` FlatBuffers 校验器边界、表深度/数量预算、位图/模式线编码与确定性排序 |
| `llvm_smt/compiler_sema_overload_inference` | Compiler | 重载特化偏序、局部类型实参综合与参数个数/命名匹配 |
| `llvm_smt/compiler_chir_closure_eh_cfg` | Compiler | CHIR 可变捕获装箱别名、异常边 SSA 支配性、常量折叠与无副作用 DCE |
| `llvm_smt/stdlib_core_math` | Stdlib | UTF-8 扫描/切片、54 项溢出策略（`QF_BV` + `QF_LIA`）、`gcd`/`lcm`/`pow`/`sqrt`、日历与 `Duration` 算术 |
| `llvm_smt/rt_asm_mc_binary_lowering` | Runtime MC | 5 平台（Linux/Darwin x86-64 & AArch64、Win64 COFF）统一汇编与 `atomics_and_hooks.ll` 经 Clang/LLVM-MC 降级逐指令解码与 6 项对抗反例验证 |
| `llvm_smt/chir_lowering_closure_vtable` | Compiler | CHIR 闭包/虚表/降级 56 份文件（15 Z3 证明 + 10 反例 + 307 符号） |
| `llvm_smt/codegen_abi_rtti_dwarf` | Compiler | SysV/Win64/AAPCS64 ABI、RTTI、EH LSDA 与 DWARF 50 份文件（64 Z3 证明 + 17 反例 + 8,400 布局校验） |
| `llvm_smt/frontend_parse_macro_driver` | Compiler | 前端词法/解析/宏/驱动 72 份文件（26 Z3 证明 + 7 状态机 + 14 反例） |
| `llvm_smt/llvm_passes_cj_pipeline` | Compiler | `cjcj/llvm_passes/` 仓颉专属 LLVM Pass 97 份文件（状态点/屏障/混淆/布局管线 Z3 证明） |
| `llvm_smt/sema_flow_patterns_generics` | Compiler | Sema 数据流/模式匹配/泛型 51 份文件（41 Z3 证明 + 25 反例） |
| `llvm_smt/chir_remaining_100pct` | Compiler | CHIR 剩余 59 份文件补齐（62 Z3 证明 + 33 反例） |
| `llvm_smt/sema_remaining_100pct` | Compiler | Sema 剩余 112 份文件补齐（64 Z3 证明 + 7 状态机 + 33 反例） |
| `llvm_smt/codegen_driver_remaining_100pct` | Compiler | CodeGen/Driver 剩余 110 份文件补齐（61 Z3 证明 + 5 状态机 + 34 反例） |
| `llvm_smt/cjcj_final_100pct` | Compiler | `cjcj` 最终 91 份文件封顶 **797/797 = 100%**（核心包 710/710 = 100%） |
| `llvm_smt/llvm_cangjie_upstream_passes` | `cjcj-llvm` | `cjcj-llvm` 98 份上游仓颉定制 Pass/IR/CodeGen 文件（25 Z3 证明 + 27 反例，与既有 48 文件合计覆盖 118 份 `cjcj-llvm` 源码） |
| `llvm_smt/chir_top_l0_symbols` | Compiler | CHIR 12 个最高决策点 Top-L0 符号分支级模型（覆盖 2,083 静态决策点，全部升格至 L2） |
| `llvm_smt/sema_wasm_top_l0_symbols` | Compiler | Sema/Parse/AST/Wasm 14 个 Top-L0 符号分支级模型（539 Z3 证明 + 16,712 状态 + 32 反例） |
| `llvm_smt/cjcj_codegen_driver_top_l0` | Compiler | CodeGen/Driver/Frontend 35 个 Top-L0 符号分支级模型（43 Z3 定理 + 76 反例，覆盖 1,370 决策点） |
| `llvm_smt/cjcj_parse_macro_meta_top_l0` | Compiler | Parse/Macro/AST/Modules 35 个 Top-L0 符号分支级模型（35 Z3 定理 + 35 反例） |
| `llvm_smt/chir_sema_top_l0_guards` | Compiler | Top-L0：CHIR/Sema 50 个符号（69 定理 + 83 反例，6 项见证） |
| `llvm_smt/codegen_wasm_top_l0_contracts` | Compiler | Top-L0：CodeGen/Wasm 48 个符号（72 定理 + 87 反例，11 项见证）；另 2 个 v0.0.10 新符号延后 |
| `llvm_smt/wasm_host_import_abi_contract` | Compiler | Wasm 宿主导入 ABI 契约：四类宿主 × 导入签名 + 85 个反例对照（不计入符号级 L2） |
| `llvm_smt/browser_reentrancy_and_index_refinement` | Compiler | 浏览器编译器重入与 `ArenaMethodIndex` 精化（15 定理 + 32 反例，19 项见证；不计入符号级 L2） |
| `llvm_smt/cjcj_top_l0_contracts` | Compiler | 编译器 Top-L0 符号模型 |
| `llvm_smt/llvm_passes_32bit_align_invariant` | LLVM | 指针位宽与对齐不变量 |
| `llvm_smt/chir_llvm_tv` | SMT | CHIR、LLVM、Wasm 翻译验证（258 对） |
| `llvm_smt/deep_cjcj_chir_opt` | SMT | 常量求值、范围、优化与代码生成（184 对） |
| `llvm_smt/deep_cjcj_frontend` | SMT | 词法、解析、名称修饰、模块与增量编译（140 对） |
| `llvm_smt/sema_extension_contracts` | SMT | 泛型、重载、继承、模式与宏（175 对） |
| `llvm_smt/deep_http_json_io` | SMT | HTTP、JSON、编解码与流（200 对） |
| `llvm_smt/deep_stdlib_core_ast_regex` | SMT | 标准库核心、语法树、正则表达式、反射与平台接口（190 对） |
| `llvm_smt/deep_tools_llvm` | SMT | 工具与 LLVM 状态点、屏障及栈槽（60 对） |
| `llvm_smt/deep_wasm_plugin_ffi` | SMT | Wasm、浏览器宿主、插件与 FFI（183 对） |
| `llvm_smt/spec_conformance` | SMT | 语言规范与编译器语义（164 对） |
| `llvm_smt/stdlib_algo_numeric` | SMT | 集合、排序、数值与编码（163 对） |
| `llvm_smt/tools_deep` | SMT | cjpm、cjlint、cjfmt、LSP、HLE 与计数器（187 对） |
| `llvm_smt/deep_stdlib_stdx` | SMT | 标准库与 stdx 核心函数（61 对） |
| `llvm_smt/deep_cjcj_llvm_backend` | SMT | cjcj-llvm 栈图编码与后端下降（132 对） |
| `llvm_smt/chir_alive2_tv` | SMT | CHIR 原生/Wasm 下降、类型转换、分析与布局的翻译验证（518 对） |
| `llvm_smt/deep_driver_build` | SMT | 编译器驱动的命令行、构建流水线与增量缓存（207 对） |
| `llvm_smt/deep_wasm_browser_e2e` | SMT | Wasm 浏览器 ABI、VFS 与运行时宿主接口（182 对） |
| `llvm_smt/deep_gc_safepoint_abi` | SMT | 编译器、cjcj-llvm 与运行时之间的 GC 安全点和布局 ABI（214 对） |
| `llvm_smt/deep_stdlib_stdx_safety` | SMT | 标准库与 stdx 的内存、锁、索引与算术安全（383 对） |
| `llvm_smt/deep_stdx_json_syntax` | SMT | stdx JSON、编解码、日志与序列化（214 对） |
| `llvm_smt/deep_cjcj_sema_macro` | SMT | 语义分析、宏展开与编译器剩余函数（810 对） |
| `llvm_smt/deep_stdlib_l0` | SMT | 标准库原生函数与边界条件（211 项证明、236 项变异对照） |
| `llvm_smt/deep_tools` | SMT | cjpm、cjfmt、cjlint 与 LSP（226 对） |
| `llvm_smt/deep_cjcj_sema_generics` | SMT | 语义分析、泛型约束与宏（360 对） |
| `llvm_smt/deep_cjcj_diag_macro_basic` | SMT | 诊断、宏与基础数据结构（280 对） |
| `llvm_smt/deep_cjcj_chir_algebra` | SMT | CHIR 代数、区间、图与死代码消除（408 对） |
| `llvm_smt/deep_cjcj_wasm_lltext` | SMT | Wasm 二进制布局与 LLVM 文本输出（255 对） |
| `llvm_smt/deep_stdlib_math_time_unicode` | SMT | 标准库数学、时间与 Unicode（360 对） |
| `llvm_smt/deep_cjcj_ast_parse_inc` | SMT | AST、词法、语法与增量解析（332 对） |
| `llvm_smt/deep_cjcj_modules_cjo` | SMT | 模块导入、绑定与 CJO 序列化（337 对） |
| `llvm_smt/deep_cjcj_bchir_ast2chir` | SMT | BCHIR 解释、常量折叠与 AST 到 CHIR 转换（326 对） |
| `llvm_smt/deep_stdlib_core_io_regex` | SMT | 标准库核心、I/O 与正则表达式（332 对） |
| `llvm_smt/deep_tools_l0_sweep` | SMT | 工具链剩余函数、HLE 与 TOML（265 对） |
| `llvm_smt/deep_cjcj_chir_mono_types` | SMT | CHIR 单态化、类型布局与分派（339 对） |
| `llvm_smt/deep_runtime_l0_bmc` | SMT | 运行时剩余 121 个有函数体的符号与 132 项有界性质（253 对） |
| `llvm_smt/deep_cjcj_codegen_llvm` | SMT | 代码生成、ABI、运行时布局与 LLVM 优化（425 对） |
| `llvm_smt/deep_cjcj_plugin_inc` | SMT | 插件、条件编译、增量编译与宏展开（307 对） |
| `llvm_smt/deep_cjcj_sema_expr_flow` | SMT | 表达式类型检查、初始化与控制流分析（335 对） |
| `llvm_smt/deep_stdlib_fs_sync_random` | SMT | 标准库文件系统、同步、队列、随机采样与数据库（439 对） |
| `llvm_smt/declaration_calls` | 声明 | SysV 标量调用 1,588 对、定长参数绑定 753 对、整数与浮点比较 66 对 |
| `llvm_smt/stdx_body_contracts` | stdx | TLS、X.509、原生适配和对象生命周期（61 对，80 个静态决策点）；[版本与证明边界](../llvm_smt/stdx_body_contracts/README.md) |
| `llvm_smt/v011_contracts` | v0.0.11 | 构建脚本 13 对、线程 ID 与 CGProfilePass 10 对；[快照与适用条件](../llvm_smt/v011_contracts/README.md) |
| `llvm_smt/fail_closed_contracts` | Compiler / Runtime | Wasm 处理器边拒绝、信号处理器注册与 libc 符号、宿主页大小、地址等待错误（15 组 Z3 证明与反例；[版本与适用条件](../llvm_smt/fail_closed_contracts/README.md)） |
| `llvm_smt/ast_decoder_contracts` | AST 与 CHIR 解码 | 小端与 UTF-8 往返、CHIR 缓冲区边界、词法推进和运算符优先级；[版本与适用条件](../llvm_smt/ast_decoder_contracts/README.md) |
| `llvm_smt/chir_opt_contracts` | CHIR 优化与代码生成 | 逃逸格、标量替换、饱和与幂溢出、支配关系和宏包回退；[版本与适用条件](../llvm_smt/chir_opt_contracts/README.md) |
| `llvm_smt/arraycopy_contracts` | Runtime | ZGC 数组复制：粒度分块的推进与页年龄、反向循环边界、重叠批量复制（25 组 Z3 证明与反例）；[版本与适用条件](../llvm_smt/arraycopy_contracts/README.md) |
| `llvm_smt/ast_cache_contracts` | Compiler | AST 哈希编码的单射性、缓存版本与枚举分界、文件记忆失效（10 组 Z3 证明与反例）；[版本与适用条件](../llvm_smt/ast_cache_contracts/README.md) |
| `llvm_smt/temp_session_contracts` | Compiler | 驱动临时文件会话：并发与嵌套编译的隔离、工具线程绑定、信号清理和输出路径冲突（穷举状态与编译配置，含反例）；[版本与适用条件](../llvm_smt/temp_session_contracts/README.md) |

### 自动验证条件生成（13 组）

`python3 scripts/verify_all.py --suite vcgen` 读取 `RT_ROOT`、`CJCJ_ROOT`、`STDLIB_ROOT`、`STDX_ROOT`、`TOOLS_ROOT`。也可使用统一入口的同名仓库参数。每组使用实时源码和清单，普通回放保留已审阅的契约。扩展组按声明位置扣除同仓基础组已选中的实现。

| 仓库 | 套件与正反验证对数 |
|---|---|
| cjcj | `vcgen/vcgen_cjcj_frontend` 12,252、`vcgen/vcgen_cjcj_backend` 7,980、`vcgen/vcgen_cjcj_ext` 4,707 |
| cjcj-runtime | `vcgen/vcgen_runtime` 1,962、`vcgen/vcgen_runtime_ext` 2,451 |
| cjcj-std | `vcgen/vcgen_stdlib` 11,061、`vcgen/vcgen_stdlib_ext` 1,669 |
| cjcj-stdx | `vcgen/vcgen_stdx` 1,421、`vcgen/vcgen_stdx_cj` 6,278、`vcgen/vcgen_stdx_ext` 221、`vcgen/vcgen_stdx_crypto_tls` 1,125 |
| cjcj-tools | `vcgen/vcgen_tools` 2,495、`vcgen/vcgen_tools_ext` 637 |

共 55,199 对，新增 3,011 对，新增 4,451 对，新增 2,363 对。每对要求同一模型的正向反例查询返回 UNSAT，变异查询返回 SAT。部分模型证明边界、非空或算术性质，部分检查选定路径的行为与冻结契约一致。后者可能保留基线已有的缺陷。符号账本按声明去重，排除五仓统计范围外的 `llvm_passes/` 和 `cjcj-llvm`，仅在源码与套件摘要匹配时计入 L2。部分套件另有 `FINDINGS.md`，说明原始源码上的观察与适用条件。

---

## 4. 覆盖率、变异与翻译验证引擎（`engines/`，9 套）

| 引擎目录 | 定位 | 核心成果与运行方式 |
|---|---|---|
| `engines/symbol_coverage_engine` | Step A1 | 五仓符号覆盖率（2,111 文件 / 56,293 符号 / 166,593 决策点，L2+L3 **99.29%**，`cjcj-runtime` **99.90%**） |
| `engines/cbmc_branch_mcdc` | Step A2 | 46 个 CBMC 桩真实 C 分支（**90.74%**）与 LLVM MC/DC（**79.11%**）覆盖率采集与门禁，含 30 个原生扩展驱动与单测 |
| `engines/rt_branch_mutation` | Step B1 | `cjcj-runtime` 真实源码分支变异引擎与存活变异体分类台账（本地需预编译 `cjc` SDK 运行实时活动） |
| `engines/cjcj_branch_mutation` | Step B2 | `cjcj` 编译器真实源码分支变异引擎（`test_branch_mutator.py` 离线单测在 CI 中运行） |
| `engines/chir_alive2_tv` | Step C1 (v1) | 外部零侵入 CHIR Alive2 风格翻译验证（59/59 函数证明 + 16/16 反例；75 份 `.smt2` 离线 Z3 重放在 CI 中执行） |
| `engines/chir_alive2_tv_v2` | Step C1 (v2) | 外部 CHIR/LLVM/SSA 翻译验证（新增 77 复杂函数，与 v1 合计 136 函数；165/165 UNSAT 精化含 11 项 LLVM mem2reg SSA + 33/33 变异反例；198 份 `.smt2` 离线 Z3 重放在 CI 中执行） |
| `engines/wasm32_chir_to_llvm_tv` | Step C2 (wasm32) | wasm32 CHIR→LLVM 翻译验证；101 份 `.smt2` 离线 Z3 重放（67 UNSAT + 34 SAT）在 CI 中执行 |
| `engines/chir_to_llvm_tv` | Step C2 | 外部零侵入 CHIR→LLVM 降级翻译验证（56 函数 / 583 UNSAT 义务 + 25/25 合法 LLVM 变异反例） |
| `engines/chir_smt_corpus` | Step C3 | 真实生产包 CHIR SMT 语料提取与校验引擎（覆盖 `rt_*`、`stdlib`、`sema`/`chir` 语料） |

---

## 5. 6 仓 ABI 守卫、源码锚点与覆盖率门禁

- `abi_matrix/check_abi_6repos.py`：跨 `cjcj`、`cjcj-runtime`、`cjcj-std`、`cjcj-stdx`、`cjcj-tools`、`cjcj-llvm` 的 `TypeInfo`、ZGC 常量、Wasm 结构体 RMW 与 5 架构汇编守卫。
- `scripts/check_source_anchors.py`：扫描全部 252 份 `anchors.json`，验证 72,340 条文件锚点与其标注符号未发生漂移。
- `scripts/coverage_report.py`：强制校验 `cjcj-runtime`（14/14，142/142 文件 100%）与 `cjcj` 核心包（17/17，714/714 文件 100%）覆盖率门禁。
