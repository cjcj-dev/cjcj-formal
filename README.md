# cjcj-formal

246 个验证套件 · 250 个执行步骤 · 9 套分析引擎 · 五仓 L2+L3 覆盖率 **94.69%**

## 五仓符号覆盖率

| 仓库 | 生产文件 | 符号 | L0 | L1 | L2 | L3 | L2+L3 | 覆盖率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 142 | 4,840 | 399 | 3 | 4,438 | 0 | 4,438 | **91.69%** |
| cjcj | 802 | 25,186 | 868 | 2 | 24,301 | 15 | 24,316 | **96.55%** |
| cangjie-runtime | 568 | 14,084 | 1,083 | 61 | 12,755 | 185 | 12,940 | **91.88%** |
| cangjie-stdx | 358 | 8,843 | 444 | 37 | 8,030 | 332 | 8,362 | **94.56%** |
| cjcj-tools | 241 | 3,340 | 88 | 5 | 3,247 | 0 | 3,247 | **97.22%** |
| **合计** | 2,111 | 56,293 | 2,882 | 108 | 52,771 | 532 | 53,303 | **94.69%** |

## 验证规模

| 项目 | 规模 | 结果 |
|---|---|---|
| TLA+ | 142 组，154 份规约，另有 1 份 Wasm JSPI 规约 | 语言规范 18 章 |
| CBMC | 14 组，46 个源码直连桩 | C 分支 4,764/5,250（90.74%），LLVM MC/DC 761/962（79.11%） |
| LLVM/SMT | 77 组，29 份 `.ll`，5 架构 | Wave 36–37 本次新增 14 组，4,841 项 UNSAT，4,866 项 SAT |
| VCGen | 13 组 | 5 仓 |
| 源码锚点 | 6 仓，245 份清单，68,113 条锚点 | 运行时核心 142/142，编译器核心 714/714 |
| 源码决策点 | 166,593 个 | L0 符号中 11 个 |
| 翻译验证 | CHIR/LLVM/SSA 136 个函数，CHIR→LLVM 56 个函数 | 离线重放 374 份 `.smt2` |

## 快速运行

```bash
TMPDIR=/tmp python3 scripts/verify_all.py \
  --require-tlc --require-cbmc --require-all-repos \
  --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100 \
  --rt /path/to/cjcj-runtime --cjcj /path/to/cjcj \
  --stdlib /path/to/cangjie-runtime --stdx /path/to/cangjie-stdx \
  --tools /path/to/cjcj-tools --llvm /path/to/cjcj-llvm
```

## 文档与报告

- [验证套件清单](docs/SUITES.md)
- [缺陷台账](docs/FINDINGS.md)
- [五仓符号与决策点覆盖报告](engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md)
- [CBMC 分支与 MC/DC 覆盖报告](engines/cbmc_branch_mcdc/REPORT.md)
- [CI 验证流程](.github/workflows/formal.yml) · [六仓固定提交](pins.json)
