# ZGC 数组复制契约

`python3 llvm_smt/arraycopy_contracts/run.py` 离线检查 `z_mcc_barriers.cj` 中引用数组和结构体数组的堆内复制。25 组 Z3 查询各含可达场景、UNSAT 证明和 SAT 反例，反例公式还须可被证伪；循环用不变式与递减量归纳，不展开次数。另在 64 字节粒度上直接执行循环，与 `memmove` 比较。`scripts/verify_all.py --suite llvm` 包含此步骤。

`snapshot.json` 保存源文件摘要，`snapshot.py` 同时核对模型引用的源码片段：

```sh
python3 llvm_smt/arraycopy_contracts/snapshot.py "$RUNTIME"
```

`RUNTIME` 为 cjcj-runtime `f6d24bca4c7f19a67d58e351c2f1a3daf3bc8f17`。五仓覆盖基线早于该提交，本套件不登记符号。

## 证明边界

- 原子访问对齐：`zBarAcqLoad` 与 `zBarRelStore` 为 8 字节原子访问，快速路径要求 `dst` 与 `src` 同时对齐。只检查 `dst` 时出现未对齐的读取，只检查 `src` 时出现未对齐的写入；Z3 与循环执行各自给出具体地址。
- 正向推进：地址按 8 字节对齐时，每轮 `toBoundary > 0`，剩余字数严格减少，对齐保持到下一轮。去掉对齐检查后，粒度内偏移为 `granuleBytes - 4` 时 `toBoundary == 0`，状态不再变化；凡未对齐且越过首个粒度的复制，下一轮必然停滞。
- 反向推进：`inGranule` 含 `+ 1`，任何对齐下都会推进。对齐检查在这里保证的是每个槽位完整落在已查询年龄的粒度内；未对齐时槽位可能跨粒度。
- 页年龄：每块只查询一次页表，块内所有引用槽位与查询地址同属一个粒度。把 `toBoundary` 改为向上取整虽能推进，却会跨粒度。24 字节 `{word, ref, word}` 循环按引用地址 `d + 8` 查询，按 `d` 查询会出错。
- 反向结构体循环：`srcSize >= stride` 时，`maxLast - lastOff >= stride` 不回绕，`lastOff` 停在最后一个完整元素，随后逐个递减到 0，访问均在 `srcSize` 内。缺少长度检查或使用旧条件 `lastOff + stride < srcSize` 会越界。内联路径的旧条件在长度检查之后与新条件等价，改写没有改变其行为。
- 重叠：`dst > src` 且 `dst - src >= 32` 时，先读四字再写回与逐槽降序复制的结果相同；每个批次和单槽都保持 `memmove` 的中间状态，正向分支同理。`>= 32` 是充分条件，不是必要条件：距离为 8 至 24 字节时结果仍相同。条件依赖调用方已判定 `dst > src`，否则差值回绕后也会满足。

假设堆基址按粒度对齐、粒度为 2^3 至 2^40 字节、地址低于 2^62（重叠模型为 2^47）、`stride` 非零且为 32 位。复制按单线程的原始位模式建模，不涉及并发标记、指针着色、自愈写回和 `gctib` 位图遍历。
