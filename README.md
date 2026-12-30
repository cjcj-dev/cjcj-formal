# cjcj-formal

`cjcj-formal` 是面向 `cjcj-dev` 生态（`cjcj`、`cjcj-runtime`、`cangjie-runtime`、`cangjie-stdx`、`cjcj-tools`、`cjcj-llvm`）的统一形式化验证套件。每条正向安全不变量证明均配对显式反例对照（Negative Control）与见证动作可达性检查，确保缺陷变体必然触发对应性质违背，避免验证空过。

## 验证套件总览

| 套件 | 目录 | 验证规模 | 工具链 | 验证目标 |
|---|---|---|---|---|
| **1. TLA+ 并发模型** | `tla/` | 12 个 TLA+ 规约（含 `tla/existing/cbmc/` 3 个 C 状态机模型） | 零依赖 Python 穷举 BFS + TLA+ TLC | 覆盖运行时加载器、调度器、网络轮询、Wasm 线程与监视器、TLS 会话及 ZGC 核心并发协议（`tla/existing/`、`tla/zgc/`、`tla/sched_loader/`、`tla/wasm_tls/`）。 |
| **2. CBMC 有界模型检验** | `cbmc/` | 5 个源码直连验证桩（`cbmc/harnesses/`） | GCC/Clang（ASan + UBSan）+ CBMC | 直接 `#include` 生产 C 源码（或逐行对齐实现），验证内存边界、指针合法性、整数防溢出、分配器匹配及有界终止。 |
| **3. LLVM IR 与位向量 SMT** | `llvm_smt/` | 4 个 LLVM IR / 位向量用例（`llvm_smt/cases/`） | `z3`（缺失时自动回退至纯 Python 精确位向量求解器）+ Alive2（`alive-tv`） | 针对真实编译器与 LLVM 变换做精确位向量等价性证明：`ti.align` 的 `zext` 与 `sext`（对齐值 `128`）、ZGC 读屏障快路径掩码与 `lshr 16` 去色、`Option<RefType>` 空指针 niche 往返、无 `nsw` 溢出的斐波那契哈希与 2 次幂掩码。 |
| **4. 6 仓 ABI 矩阵与源码锚点** | `abi_matrix/`、`scripts/` | 6 仓静态守卫 + 34 项源码锚点 + 跨平台差分生成器 | 纯 Python 3 + 仓颉差分测试生成器 | 检查 6 仓 TypeInfo / Enum / ZGC ABI 布局与结构守卫，校验模型到源码的 34 项锚点同步，并生成 Native 与 Wasm32 差分类型矩阵测试。 |

### 各套件明细

**1. TLA+ 并发模型（12 个规约）**
- `tla/existing/`（4 个）：`PackageInitPurge.tla`、`TimDescGrowPurge.tla`、`WasmReenterMonitor.tla`、`AtomicBufPool.tla`，入口为 `tla/existing/verify_formal.py`。
- `tla/zgc/`（3 个）：`ZgcRelocateClaim.tla`、`ZgcLocalRegion.tla`、`ZgcSafepointHandshake.tla`，入口为 `tla/zgc/bfs_zgc.py`。
- `tla/sched_loader/`（3 个）：`SchedWorkStealingPark.tla`、`LoaderDlopenUnload.tla`、`NetpollerSchdfdClose.tla`，入口为 `tla/sched_loader/bfs_sched_loader.py`。
- `tla/wasm_tls/`（2 个）：`WasmExecContextThreads.tla`、`TlsSessionWatchdog.tla`，入口为 `tla/wasm_tls/bfs_wasm_tls.py`。

**2. CBMC 验证桩（5 个，入口 `cbmc/run_cbmc.py`）**
- `harness_tls_sessions.c`：直连 `cangjie-stdx` 的 `src/stdx/net/tls/native/sessions.c`，校验 `CopySession` 无自递归重试及会话与 DER 缓冲区分配释放配平。
- `harness_json_escape.c`：直连 `cangjie-stdx` 的 `src/stdx/encoding/json/native/json_string_escape.c`，校验 64 位转义计数防 `UINT32_MAX` 回绕、`INT64_MAX` 溢出保护及无越界写入。
- `harness_sockbuf_refcnt.c`：直连 `cangjie-runtime` 的 `stdlib/libs/std/net/native/socket_buffer.c`，校验引用计数 CAS 禁止从 0 递增、无重复释放、关闭后无泄漏。
- `harness_tls_provider.c`：直连 `cangjie-stdx` 的 `src/stdx/net/tls/native/provider.c` 与 `provider_helper.c`，校验 `PROVIDER_CTX` 先原子置空再销毁读写锁、`GetCertSha256Hex` 使用标准 `calloc`/`free` 堆，以及全部 OpenSSL 失败分支无泄漏。
- `harness_eh_leb128.c`：锚定 `cjcj-runtime` 的 `packages/rt_obj/eh_lsda.cj`，校验任意畸形字节流下的 ULEB128/SLEB128 解码、调用点扫描与动作链遍历均无越界读、无移位未定义行为且有界终止。

**3. LLVM IR / 位向量 SMT 用例（4 个，入口 `llvm_smt/run_alive2.py`）**
- `llvm_smt/cases/align_zext_vs_sext.ll`
- `llvm_smt/cases/zgc_read_barrier_mask.ll`
- `llvm_smt/cases/option_ref_niche.ll`
- `llvm_smt/cases/overflow_wrapping_hash.ll`

## 本地快速运行

所有 Python 验证器默认零外部依赖即可运行；检测到 `tlc`（或 `TLA2TOOLS_JAR`）、`cbmc`、`z3`、`llvm-as`、`alive-tv` 时会自动启用对应外部证明器。

```bash
# 运行全部 4 个套件（指定已检出的 6 个仓库路径；若位于同级目录也可自动探测）
python3 scripts/verify_all.py \
  --rt /path/to/cjcj-runtime \
  --cjcj /path/to/cjcj \
  --stdlib /path/to/cangjie-runtime \
  --stdx /path/to/cangjie-stdx \
  --tools /path/to/cjcj-tools \
  --llvm /path/to/cjcj-llvm

# 按需单独运行某一套件或脚本
python3 scripts/verify_all.py --suite tla
python3 cbmc/run_cbmc.py --stdx /path/to/cangjie-stdx --stdlib /path/to/cangjie-runtime
python3 llvm_smt/run_alive2.py
python3 abi_matrix/check_abi_6repos.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
python3 scripts/check_source_anchors.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
```

若要求缺少外部工具或仓库时直接失败（而非跳过），传入严格开关：

```bash
TLA2TOOLS_JAR=/usr/local/lib/tla2tools.jar \
  python3 scripts/verify_all.py \
    --require-tlc \
    --require-cbmc \
    --require-alive2 \
    --require-all-repos \
    --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
```

### Native 与 Wasm32 类型矩阵差分生成器

`abi_matrix/generate_type_matrix.py` 可生成可执行的仓颉测试源码，覆盖 `Int64`、`String`、`Object`、`Array<Int64>`、`VArray<Int64, $4>`、`VArray<Int64, $8>`、`CPointer<Int64>`、`Option<Int64>`、`Option<Object>`、递归 `Node`（`Option<Node>`）、`@C[align: 64]` 与 `@C[align: 128]` 的子类型判断、接口扩展、泛型装箱及 `std.reflect` 查询：

```bash
python3 abi_matrix/generate_type_matrix.py --mode native -o /tmp/type_matrix_native.cj
python3 abi_matrix/generate_type_matrix.py --mode wasm   -o /tmp/type_matrix_wasm.cj
# 分别编译并执行两个目标，对比规范输出行 `CASE|...`
```

## 防止模型与源码漂移

1. **固定源码版本（`pins.json`）**：CI 按 `pins.json` 中记录的提交哈希检出各 `cjcj-dev/*` 仓库，保证模型与对应源码版本绑定。
2. **源码锚点校验（`**/anchors.json`，共 34 项）**：`tla/zgc/anchors.json`（10 项）、`tla/sched_loader/anchors.json`（8 项）、`tla/wasm_tls/anchors.json`（4 项）、`cbmc/anchors.json`（6 项）和 `llvm_smt/anchors.json`（6 项）声明了每个模型抽象的仓库、文件路径与符号。`scripts/check_source_anchors.py` 会在任意锚定文件或符号被删除、改名且未同步更新模型时立即报错。
3. **跨仓 ABI 与结构守卫（`abi_matrix/check_abi_6repos.py`）**：直接在检出的仓颉与 C/C++ 源码上校验位级布局和安全约束：
   - `cjcj-runtime`：禁止对共享 Wasm 上下文做整结构体读写修改（`guard1`）、禁止静默丢弃容量上限（`guard2`）、强制使用 `tiIsGenericInstance` 谓词（`guard3`）、校验 64/32 位 `TypeInfo` 偏移与 ZGC ABI 常量（`guard4`）。
   - `cjcj`：校验 `TypeInfoLayout` 偏移与字段索引、`UG_COMMON_ENUM_KIND`、`IRBuilderTypeInfo.cj` 对 `ti.align` 使用 `CreateZExt`（禁用 `CreateSExt`），以及 `EmitPrespecializedTypeInfoRecord` 通过 `LLVMSelfhostGlobalVariableCopyAttributes` 复制全局变量属性。
   - `cangjie-runtime`：校验 `std.reflect` 在 `x86_64`、`aarch64`、`arm`、`wasm32` 上的 `TypeInfo` 字段偏移。
   - `cangjie-stdx`：校验 `CJ_TLS_DYN_SetSession`/`CJ_TLS_DYN_AddSession` 无自递归、`GetCertSha256Hex` 不使用 `OPENSSL_secure_malloc`，以及 `TlsSocket.keylessCallback` 使用 `ConcurrentHashMap`。
   - `cjcj-tools`：校验 `cjpm` 的规范 Wasm 目标三元组定义（`wasm_target.cj`）。
   - `cjcj-llvm`：校验 `CJBarrierLowering.cpp` 的 ZGC 常量（`ZPointerFixedAddressShift == 16`、`kCjHeapRangeCap == 100`、`ThreadGCDataABI` 偏移）及原子加载屏障对 `std::optional<AtomicOrdering>` 的解码逻辑。

## 已发现的真实缺陷汇总

在基线源码上运行穷举 BFS 与模型检验时，形式化验证累计定位 11 项真实并发与生命周期缺陷，其中 9 项可触及缺陷已随 `v0.0.9` 修复合入主线：

| 模型 / 模块 | 编号与位置 | 违背不变量 | 修复状态 | 缺陷摘要 |
|---|---|---|---|---|
| `PackageInitPurge` | `tla/existing/PackageInitPurge.tla` | `NoStrandedSleeper` | 已修复（`cjcj-runtime@c7c74817`） | `purge` 清零 futex 字而未递增序列号，正在等待的线程可能永久滞留且无唤醒者。 |
| `ZgcLocalRegion` | F1（`zLocalAddRoot`） | `LiveRefsVisible` | 已修复（`cjcj-runtime@e319d3de`） | 被调方写入调用方本地对象时，根记录登记在最内层区域；内层退出时丢弃该根记录，而外层对象仍然存活。 |
| `ZgcLocalRegion` | F2（`zMccEndLocalRegion`） | `NoStaleFrameRead` | 已修复（`cjcj-runtime@e319d3de`） | 终结器内部开启新区域触发帧栈扩容并释放旧数组后，`End` 仍沿用旧帧指针读取快照字段。 |
| `ZgcLocalRegion` | F3（`zRunFinalizersFrom`） | `NoDroppedFinalizer` | 已修复（`cjcj-runtime@e319d3de`） | 终结器执行过程中新注册的终结器未被排空循环消费即被丢弃。 |
| `ZgcLocalRegion` | F4（`zMccEndLocalRegion`） | `NoStrandedFrame` | 已修复（`cjcj-runtime@e319d3de`） | 异常展开跳过内层 `End` 后，已失效帧滞留栈顶，导致外层 `End` 的 `ownerFA` 校验持续失配。 |
| `ZgcLocalRegion` | F5（`zLocalThreadData`） | `NoPrematureRelease` | 规划至 `v0.0.10` | 本地状态按 `sysCarrierTid()` 索引；若同一载体线程上多任务交错，一个任务的 `End` 可能提前释放另一任务的存活对象（需配合调度器按协程解绑钩子）。 |
| `ZgcSafepointHandshake` | F6（`syncGcPauseBegin` / `zPauseBegin`） | `CanFinish` | 潜伏（无生产调用方） | 两道暂停门同时拉起存在潜在死锁（当前生产路径尚无 `syncGcPauseBegin` 调用方）。 |
| `LoaderDlopenUnload` | F1（`loaderBindLibraryImage`） | `NoBindToClosingEntry` | 已修复（`cjcj-runtime@e319d3de`） | 按库基名查找时复用了 `CLOSING` 槽位，随后卸载流程将其清零，导致加载返回成功但目录项缺失且 `dlopen` 句柄泄漏。 |
| `LoaderDlopenUnload` | F2（`buildPackageSnapshot`） | `NoChildUnmapDuringSnapshot` | 已修复（`cjcj-runtime@e319d3de`） | `loaderCollectSubPackages` 返回其他库子包原始指针后释放目录锁，但仅固定根库，子包所属库并发卸载时会读取已映射回收的内存。 |
| `LoaderDlopenUnload` | F3（`loaderLoadCJLibrary`） | `NoLeakedHandle` | 已修复（`cjcj-runtime@e319d3de`） | 并发首次加载各自执行 `dlopen`，目录项只保留一份句柄且卸载只关闭一次，重复句柄泄漏导致镜像滞留。 |
| `TlsSessionWatchdog` | `src/stdx/net/tls/sessions.cj` | `NoPrematureEviction` | 已修复（`cangjie-stdx@47d317e6`） | 无锁 `queue.peek()` 检查过期后再执行 `queue.tryRemove()`，与 `enqueue()` 容量淘汰并发交错时存在 TOCTOU 竞态，可能误删未过期会话。 |

## CI 流水线

`.github/workflows/formal.yml` 定义了完整的自动化验证流程（`ubuntu-latest`，超时 45 分钟）：

- **触发方式**：
  - `push`（`main`、`master` 分支）
  - `pull_request`
  - `schedule`（每日 `0 2 * * *` UTC）
  - `workflow_dispatch`（提供可选布尔参数 `require_alive2`，默认 `false`）
  - `repository_dispatch`（事件类型 `formal-verify`、`repo-updated`）
- **工具安装**：安装 `openjdk-17-jre-headless`、`tla2tools.jar`（`v1.8.0`）、`cbmc`、`gcc`、`clang`、`llvm`（含 `llvm-as`）与 `python3-z3`。
- **检出与执行**：从 `pins.json` 解析 6 个 `cjcj-dev/*` 仓库的固定引用（其中 `cjcj-llvm` 稀疏检出 4 个 ABI 与锚点相关文件），运行 `python3 scripts/verify_all.py --require-tlc --require-cbmc --require-all-repos`（在 `require_alive2=true` 时追加 `--require-alive2`），将验证结果写入 GitHub Step Summary，并上传保留 14 天的 `formal-verification-log` 日志产物。
