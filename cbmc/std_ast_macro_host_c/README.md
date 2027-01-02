# std.ast 宏宿主桥

`source/macro_host_bridge.c` 是 cjcj-std `2af43fa6` 中 `libs/std/ast/native/macro_host_bridge.c` 的原文，由 `snapshot.json` 记录路径与 SHA-256。harness 直接包含这份源码，覆盖全部 9 个 `CJ_*` 入口。

```sh
python3 cbmc/std_ast_macro_host_c/run_cbmc_std_ast_macro_host_c.py --require-cbmc
```

| 用例 | 性质 |
|---|---|
| `table_validation` | 只接受大小完全相等的回调表；被拒绝的表只读取大小字段，且不改变已发布的表 |
| `null_host` | 没有宿主时 5 个查询入口返回固定的空结果，坐标写为 0 |
| `host_queries` | 参数与返回值原样转发；先准备 cleaner owner，再进入宿主；登记冲突时停止进程 |
| `owner_registration` | 第一个 owner 保持不变，重复登记成功，不同 owner 被拒绝 |
| `owner_race` | 两次登记重叠时，双方对最终 owner 的结论一致 |
| `host_task` | 缺少参数或 owner 时不启动任务；分配失败返回空；任务恰好执行一次，存储恰好释放一次 |
| `reset_notify` | 空上下文返回 -1；其余情况准备 owner 后原样转发 |

每个用例由 CBMC 证明，并单独检查用例末尾可达；有 C 编译器时再用 ASan 与 UBSan 运行抽样输入。31 个反例各改动临时副本中的一处产品源码，必须在指定检查上失败。

`owner_race` 在每次原子访问前允许另一次登记完整执行。产品代码每次登记只有一次原子访问，因此该模型覆盖两次登记的全部生效顺序。内存序按源码实参检查：发布使用 release，读取使用 acquire。

前提条件：

- 回调表的函数指针与 `HostResetNotify.callback` 非空，坐标输出指针有效。桥接代码不检查这些值。
- `run` 执行过任务后必须返回非空句柄。返回空表示任务未执行，桥接代码会回收任务存储。`submit-contract` 检查确认该前提不可省略。

传入 `--stdlib` 时，若目标树含有该文件，则要求与快照逐字节一致。更新源码后同时更新 `source/` 与 `snapshot.json`。
