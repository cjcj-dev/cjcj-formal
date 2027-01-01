# cjcj-formal

254 个验证套件 · 258 个执行步骤 · 9 套分析引擎 · 五仓 L2+L3 覆盖率 **99.29%**

## 五仓符号覆盖率

| 仓库 | 生产文件 | 符号 | L0 | L1 | L2 | L3 | L2+L3 | 覆盖率 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| cjcj-runtime | 142 | 4,840 | 5 | 0 | 4,835 | 0 | 4,835 | **99.90%** |
| cjcj | 802 | 25,186 | 75 | 0 | 25,096 | 15 | 25,111 | **99.70%** |
| cjcj-std | 568 | 14,084 | 223 | 8 | 13,668 | 185 | 13,853 | **98.36%** |
| cjcj-stdx | 358 | 8,843 | 76 | 1 | 8,434 | 332 | 8,766 | **99.13%** |
| cjcj-tools | 241 | 3,340 | 11 | 2 | 3,327 | 0 | 3,327 | **99.61%** |
| **合计** | 2,111 | 56,293 | 390 | 11 | 55,360 | 532 | 55,892 | **99.29%** |

按固定提交中的声明位置计数。2,407 个[无函数体声明](llvm_smt/declaration_calls/README.md)验证调用边界或比较语义，不代表外部实现已验证。补充 [stdx 的 61 个函数体契约](llvm_smt/stdx_body_contracts/README.md)后，未达 L2 的 401 个符号均无函数体。CI 逐仓检查 L2+L3 是否达到 98%。

`cjcj-llvm` 参加六仓 ABI 和源码锚点检查，不计入五仓分母。`build.cj` 生命周期、线程 ID 指令降级和调用图剖析使用[独立的版本快照](llvm_smt/v011_contracts/README.md)。

## 验证规模

| 项目 | 规模 | 结果 |
|---|---|---|
| TLA+ | 142 组，154 份规约，另有 1 份 Wasm JSPI 规约 | 语言规范 18 章 |
| CBMC | 14 组，46 个源码直连桩 | C 分支 4,764/5,250（90.74%），LLVM MC/DC 761/962（79.11%） |
| LLVM/SMT | 85 组，29 份 `.ll`，5 架构 | 声明契约 2,407 对，stdx 函数体契约 61 对，v0.0.11 功能契约 23 对 |
| VCGen | 13 组 | 5 仓 |
| 源码锚点 | 6 仓，252 份清单，72,340 条锚点 | 运行时核心 142/142，编译器核心 714/714 |
| 源码决策点 | 166,593 个 | L0 符号中 0 个 |
| 翻译验证 | CHIR/LLVM/SSA 136 个函数，CHIR→LLVM 56 个函数 | 离线重放 374 份 `.smt2` |

## 快速运行

按 [pins.json](pins.json) 中各仓库的 `sha` 检出验证版本。[cjcj-std](https://github.com/cjcj-dev/cjcj-std/tree/master/libs/std) 和 [cjcj-stdx](https://github.com/cjcj-dev/cjcj-stdx/tree/master/src/stdx) 的开发分支均为 `master`。`--stdlib` 和 `--stdx` 分别传入包含 `libs/std/` 和 `src/stdx/` 的仓库根目录。CI 另用 `masterSha` 检查四个独立仓库的发布布局；上面的覆盖率只适用于 `sha` 对应的验证版本。

```bash
TMPDIR=/tmp python3 scripts/verify_all.py \
  --require-tlc --require-cbmc --require-all-repos \
  --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100 \
  --rt /path/to/cjcj-runtime --cjcj /path/to/cjcj \
  --stdlib /path/to/cjcj-std --stdx /path/to/cjcj-stdx \
  --tools /path/to/cjcj-tools --llvm /path/to/cjcj-llvm
```

`cjcj-std@09843ee` 的根树与拆分前 `9343ef9:stdlib` 相同。运行器在临时目录中还原历史清单使用的 `stdlib/` 前缀，不修改检出目录或 Z3 收据。`ObjectPoolWeakRef` 还会检查旧运行时 `9343ef9:runtime/src/Heap/z/zBarrier.cpp` 的[原始快照](fixtures/9343ef9/zBarrier.cpp.txt)，由 [stdlib_layout.py](scripts/stdlib_layout.py) 校验 SHA-256；此项不验证当前运行时。

## 文档与报告

- [验证套件清单](docs/SUITES.md)
- [缺陷台账](docs/FINDINGS.md)
- [五仓符号与决策点覆盖报告](engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md)
- [CBMC 分支与 MC/DC 覆盖报告](engines/cbmc_branch_mcdc/REPORT.md)
- [CI 验证流程](.github/workflows/formal.yml) · [六仓固定提交](pins.json)
