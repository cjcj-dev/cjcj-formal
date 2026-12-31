# cjcj-formal

`cjcj-formal` 是面向 `cjcj-dev` 生态（`cjcj`、`cjcj-runtime`、`cangjie-runtime`、`cangjie-stdx`、`cjcj-tools`、`cjcj-llvm`）的统一形式化验证套件与零侵入分析引擎。所有正向安全/活性不变量均配对显式反例对照（Negative Control）与见证可达性检验，确保缺陷变体必然触发违背而不空过。

## 概览与覆盖率

| 验证维度 | 规模 | 工具链 | 覆盖摘要 |
|---|---|---|---|
| **TLA+ 并发与规范双向验证** | 142 组 / 154 规约（另含 Wasm JSPI 规约 1 份，共 155 份） | Python BFS + TLA+ TLC + Z3 | 覆盖 Runtime、语言规范全 18 章深度缺口、stdlib/stdx/tools 100% 与 Wave 30–33 Top-L0 符号模型 |
| **CBMC 有界模型检验与分支/MC/DC** | 14 组 / 46 个源码直连桩 | GCC/Clang ASan+UBSan + CBMC 6.6.0 + LLVM cov | 生产 C 分支覆盖 **90.74%**（4,764/5,250；文件并集 93.73%），LLVM MC/DC **79.11%**（761/962） |
| **LLVM IR / 编译器 SMT / 汇编 MC** | 63 组 / 29 `.ll` + Z3 + 5 架构 MC 降级 | Z3 + `llvm-as` + Clang/LLVM-MC + 可选 `alive-tv` | 覆盖 `cjcj` 全仓、98 份上游 `cjcj-llvm` 仓颉 Pass、CHIR/Sema/CodeGen/Parse Top-L0 、Wasm 宿主导入/浏览器重入契约、GC 安全点跨仓 ABI、stdlib/stdx 内存安全与 5 目标 MC 降级 |
| **6 仓文件级覆盖与门禁** | 231 份 `anchors.json` / 63,272 锚点 | `verify_all.py` + `coverage_report.py` | **`cjcj-runtime` 142/142（100.0%）**、**`cjcj` 802/802（核心 714/714，100.0%）**、**`tools` 241/241（100.0%）**、`stdlib` 552 / `stdx` 341 / `llvm` 118 文件 |
| **五仓符号级 L0–L3 账本（Step A1）** | 2,111 生产文件 / 56,293 符号 / 166,593 决策点 | `engines/symbol_coverage_engine`（零通胀口径） | **L0 3,720 · L1 116 · L2 51,925 · L3 532**（L2+L3 **93.19%**；`cjcj-runtime` L2+L3 **91.69%**） |
| **外部零侵入翻译验证与变异（Step B/C）** | 136 函数 CHIR/LLVM/SSA TV + 56 CHIR→LLVM TV + 分支变异 | `engines/chir_*_tv*` + `*_branch_mutation` | 外部 Alive2 风格 TV v1+v2 共 136 函数（273 份 `.smt2` 离线 Z3 重放全过，49/49 反例捕获）；CHIR→LLVM 583 UNSAT + 25/25 反例；wasm32 CHIR→LLVM 101 份离线重放（67 UNSAT + 34 SAT） |

## 快速运行

```bash
# 运行全部 236 步验证（232 套件 + TLC 全量 + 6 仓 ABI + 源码锚点 + 100% 覆盖率门禁）
TMPDIR=/tmp python3 scripts/verify_all.py \
  --require-tlc --require-cbmc --require-all-repos \
  --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100 \
  --rt /path/to/cjcj-runtime --cjcj /path/to/cjcj \
  --stdlib /path/to/cangjie-runtime --stdx /path/to/cangjie-stdx \
  --tools /path/to/cjcj-tools --llvm /path/to/cjcj-llvm

# 单独校验源码锚点、文件覆盖率或五仓符号级 L0-L3 账本
python3 scripts/check_source_anchors.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
python3 scripts/coverage_report.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
python3 engines/symbol_coverage_engine/symbol_coverage.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ...
```

## 目录结构

- `tla/` — 142 组 TLA+ / BFS / Z3 规约与规范双向套件（含 Wave 24–33 100% 文件覆盖与 Top-L0 符号套件）
- `cbmc/` — 14 组（46 个）直连生产 C 源码与运行时 C ABI 的 CBMC + ASan/UBSan 验证桩
- `llvm_smt/` — 63 组 LLVM IR 精化、编译器全包、`cjcj-llvm` 上游仓颉 Pass 与运行时 5 目标 MC 降级套件
- `engines/` — Step A/B/C 零侵入引擎（9 套：五仓符号级 L0–L3 账本、CBMC 分支/MC/DC、源码分支变异、外部 CHIR/LLVM/SSA 翻译验证 v1+v2、wasm32 CHIR→LLVM）
- `abi_matrix/`、`scripts/`、`docs/` — 6 仓 ABI 守卫、统一入口、覆盖率门禁与延伸台账

## CI 流水线

`.github/workflows/formal.yml` 在 `ubuntu-latest` 上并行调度 5 个验证作业（`verify-tla-bfs` 2 分片、`verify-tla-tlc`、`verify-cbmc`、`verify-llvm-abi`），自动检出 `pins.json` 指定的 6 仓固定提交（含 118 份 `cjcj-llvm` 稀疏检出），执行全部 236 步验证及 Step A/B/C 离线引擎与 374 份 `.smt2` 重放校验。

## 延伸文档

- [docs/SUITES.md](docs/SUITES.md) — 全部 232 个验证套件与 9 套 Step A/B/C 零侵入引擎的完整清单
- [docs/FINDINGS.md](docs/FINDINGS.md) — 形式化验证缺陷台账（已合入 `v0.0.9` 修复 vs `v0.0.10` 待修观察项）
- [engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md](engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md) — 五仓 L0/L1/L2/L3 符号与决策点覆盖详表
- [engines/cbmc_branch_mcdc/REPORT.md](engines/cbmc_branch_mcdc/REPORT.md) — 46 个 CBMC 桩的真实 C 分支与 MC/DC 覆盖详表
