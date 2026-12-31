# 五仓符号覆盖引擎

在本目录运行 `TMPDIR=/root/cj_build/.tmp_work python3 symbol_coverage.py`。引擎仅依赖 Python 标准库，读取五个指定工作树、四个 formal 子目录和 Wave 24、25。移入 formal 的 scripts 目录时，请一并复制 `verification_evidence.json`，或通过 `--evidence` 指定该文件。默认把报告写在脚本旁边。`--json` 和 `--markdown` 可改输出路径。

## 核对结果

`python3 -B -m unittest -v test_symbol_coverage` 检查抽取、签名消歧、负对照证据、源码变化降级、逐层汇总和每仓前 50 名。报告内的行和列从 1 开始。JSON 每仓的 `packages` 与 `by_file` 使用同一套计数。每个声明由仓库、相对路径、行和列唯一定位。

L2 要求模型的成功回放与可关联的负对照。证据来自 `runs/` 中保存的退出码和实际输出，提取逻辑在 `build_evidence.py`。一个模型可以关联多个显式声明，证明范围限于模型约束。缺少明确映射时保留较低级别。早期 `tla/existing` 模型采用模块头的路径和操作名。ABI 检查只使用显式对应的声明。没有对应符号的文件锚点不加分。

L3 的原生验证桩记录在 `profiles.json`，包含编译参数和 gcov 调用计数。单独运行正向验证桩可以测出实际触达的生产函数，即使原套件还要求其他工具。其余直接调用由 `build_evidence.py` 的 DIRECT 表与成功运行的探针输出绑定。不会把探针使用的整个包、编译器或调用链升级。决策点总数用于衡量待覆盖代码规模。

## 刷新证据

日常统计只读取证据，源码或套件摘要变化时不沿用相应的高等级。在本机重新采集可信套件的证据时，依次运行下列命令。回放需要 bubblewrap、Z3、GCC、gcov 以及各套件自己的工具链。辅助脚本将临时目录与需要写入的套件副本挂载到隔离环境中。

```sh
export TMPDIR=/root/cj_build/.tmp_work
python3 -B replay.py
python3 -B native_profiles.py
python3 -B build_evidence.py
python3 -B symbol_coverage.py
python3 -B -m unittest -v test_symbol_coverage
```

两个仅面向 LLVM 范围的外部套件没有五仓范围内的目标，读取清单后不做回放。新的证据格式或探针需要核对模型名称、正反结果和具体调用位置。完整回放未通过的套件列在中文报告中。
