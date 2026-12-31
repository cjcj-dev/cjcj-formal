# cjcj-formal

`cjcj-formal` 是面向 `cjcj-dev` 生态（`cjcj`、`cjcj-runtime`、`cangjie-runtime`、`cangjie-stdx`、`cjcj-tools`、`cjcj-llvm`）的统一形式化验证套件。所有正向安全/活性不变量均配对显式反例对照（Negative Control）与见证动作可达性检验，确保缺陷变体必然触发违背而不空过。

## 概览与覆盖率

| 验证维度 | 规模 | 工具链 | 覆盖摘要 |
|---|---|---|---|
| **TLA+ 并发与规范双向验证** | 121 组 / 152 规约（另含 Wasm JSPI 规约 1 份，共 153 份） | Python 穷举 BFS + TLA+ TLC + Z3 | 覆盖 Runtime、编译器/语言规范全 18 章、CHIR/Wasm/插件/驱动、stdlib（含 SwissTable/String）、stdx、tools 与 LLVM/ABI 双向验证 |
| **CBMC 有界模型检验** | 14 组 / 46 个源码直连验证桩 | GCC/Clang ASan+UBSan + CBMC 6.6.0 + Z3 | 直接 `#include` 生产 C 源码、运行时 C ABI 布局及二进制解析器，验证边界/所有权/清零/生命周期 |
| **LLVM IR & 编译器 SMT** | 24 组 / 20 个 `.ll` 用例 + Z3 定理 + 5 架构 MC 降级 | Z3 + `llvm-as` + Clang/LLVM-MC 预言机 + 可选 `alive-tv` | 覆盖 `cjcj-llvm` Pass、Sema/CHIR/CodeGen/CJO/Wasm/ABI、运行时 5 目标汇编 MC 降级与标准库数值算术 |
| **6 仓 ABI、锚点与门禁** | 158 份 `anchors.json` / 2,156 文件锚点 / 13,836 符号 | `verify_all.py` + `coverage_report.py` | **`cjcj-runtime` 14/14（100%，117/138 文件）**、**`cjcj` 核心 17/17（100%，354/741 文件）** |

> 其余 4 仓直接锚定：`cangjie-runtime (stdlib)` 152 文件 / 1,784 符号、`cangjie-stdx` 176 文件 / 1,714 符号、`cjcj-tools` 70 文件 / 535 符号、`cjcj-llvm` 48 文件 / 292 符号。

## 快速运行

```bash
# 运行全部 163 步验证（159 套件 + TLC 全量 + 6 仓 ABI + 源码锚点 + 100% 覆盖率门禁）
python3 scripts/verify_all.py \
  --require-tlc --require-cbmc --require-all-repos \
  --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100 \
  --rt /path/to/cjcj-runtime --cjcj /path/to/cjcj \
  --stdlib /path/to/cangjie-runtime --stdx /path/to/cangjie-stdx \
  --tools /path/to/cjcj-tools --llvm /path/to/cjcj-llvm

# 单独校验跨仓源码锚点或生成覆盖率报告
python3 scripts/check_source_anchors.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
python3 scripts/coverage_report.py --rt ... --cjcj ... --stdlib ... --stdx ... --tools ... --llvm ...
```

## 目录结构

- `tla/` — 121 组 TLA+ 规约（含 30 组规范驱动双向验证套件）、独立 Python BFS 验证器、Z3 证明与反例对照
- `cbmc/` — 14 组（46 个）直连生产 C 源码与运行时 C ABI 的 CBMC + ASan/UBSan 验证桩
- `llvm_smt/` — 24 组 LLVM IR 精化、编译器前端/Sema/CHIR/CodeGen/CJO/Wasm、后端 Pass 与运行时 MC 汇编降级套件
- `abi_matrix/`、`scripts/` — 6 仓 ABI 守卫、源码锚点校验、统一入口与覆盖率门禁
- `docs/` — 完整套件目录与缺陷跟踪清单

## CI 流水线

`.github/workflows/formal.yml` 在 `ubuntu-latest` 上并行调度 5 个验证作业（`verify-tla-bfs` 2 分片、`verify-tla-tlc`、`verify-cbmc`、`verify-llvm-abi`），自动检出 `pins.json` 指定的 6 仓固定提交，安装 OpenJDK 17、TLA+ TLC `v1.8.0`、CBMC `6.6.0`、GCC、Clang、LLVM 与 `python3-z3`，执行全量门禁并将汇总报表输出至 GitHub Actions Step Summary。

## 延伸文档

- [docs/SUITES.md](docs/SUITES.md) — 全部 159 个验证套件按仓库与类别的完整清单
- [docs/FINDINGS.md](docs/FINDINGS.md) — 形式化验证发现的缺陷台账（已合入 `v0.0.9` 修复 vs `v0.0.10` 待修观察项）
