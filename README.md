# cjcj-formal

这里收录仓颉编译器、运行时、标准库和工具链的验证模型。`tla/` 检查状态机与语言规则，`cbmc/` 验证 C 接口和内存安全，`llvm_smt/` 与 `vcgen/` 使用 SMT 检查翻译和源码契约。证明范围限于各模型的假设、输入域和展开界限。

## 运行

按 [pins.json](pins.json) 的 `sha` 将六个仓库检出到 `repos/` 下。`masterSha` 仅用于检查发布目录布局。安装 Python 3、`z3-solver`、Z3 命令行、GCC、Clang、LLVM 和 CBMC。TLC 可通过 `PATH` 中的 `tlc` 运行，或安装 Java 并设置 `TLC_JAR` 或 `TLA2TOOLS_JAR`。

```sh
python3 -B -m unittest scripts.test_verification
python3 scripts/verify_all.py --no-siblings \
  --require-tlc --require-cbmc --require-all-repos \
  --min-rt-pkg-pct 100 --min-compiler-pkg-pct 100 \
  --rt repos/cjcj-runtime --cjcj repos/cjcj --llvm repos/cjcj-llvm \
  --stdlib repos/cjcj-std --stdx repos/cjcj-stdx --tools repos/cjcj-tools
```

用 `--suite` 单独运行 `tla-bfs`、`tla-tlc`、`cbmc`、`llvm`、`vcgen` 或 `abi`。CI 的分组和离线重放命令见 [formal.yml](.github/workflows/formal.yml)。`--shard-index` 和 `--shard-count` 选择一个分片，`--list` 列出其中的规格。CI 用 `scripts/check_shards.py` 合并各分片的 `--manifest` 输出，确认每个规格恰好运行一次且通过。增删规格时要同步修改其中的 `EXPECTED`。

`--stdlib` 指向含 `libs/std/` 的仓库根目录。[布局适配器](scripts/stdlib_layout.py) 在临时目录中还原旧清单的 `stdlib/` 前缀。`ObjectPoolWeakRef` 使用校验过的 [历史快照](fixtures/9343ef9/zBarrier.cpp.txt)，不验证当前运行时。

## 参考

[套件清单](docs/SUITES.md) · [缺陷记录](docs/FINDINGS.md) · [符号覆盖报告](engines/symbol_coverage_engine/SYMBOL_COVERAGE_REPORT.md) · [CBMC 分支覆盖报告](engines/cbmc_branch_mcdc/REPORT.md) · [许可证](LICENSE)
