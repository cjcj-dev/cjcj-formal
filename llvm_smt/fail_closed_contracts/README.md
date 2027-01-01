# 失败关闭契约

`python3 llvm_smt/fail_closed_contracts/run.py` 离线运行 15 组 Z3 查询。每组先检查场景可达（SAT），再要求反性质无解（UNSAT），最后用修复前的行为或去掉一个守卫的变体得到反例（SAT）。`scripts/verify_all.py --suite llvm` 包含此步骤。

五仓固定提交早于这些修复，所以本套件不使用 `anchors.json`。`snapshot.json` 保存源码摘要、枚举、符号表和常量。用下列版本核对：

```sh
python3 llvm_smt/fail_closed_contracts/snapshot.py "$CJCJ" "$RUNTIME" "$RUNTIME_HOST"
```

| 参数 | 仓库 | 提交 |
|---|---|---|
| `CJCJ` | cjcj | `4b57e2d1dd368f78892a2a79c9738efa1ae8ceef` |
| `RUNTIME` | cjcj-runtime | `e65b2ddd2a95fe39ba1f4002a2b30f30c81b706d` |
| `RUNTIME_HOST` | cjcj-runtime | `ad08299aaefb0dcf4b0f64dcd7b3e869a8845660`（尚未进入 master） |

## 证明边界

- `wasm.*`：带处理器边的 `RAISE_EXCEPTION` 和所有 `TRY_*` 终结指令都必须记录编译错误，不带处理器的 raise 仍可编译。`TRY_SPAWN` 不在显式拒绝分支中，由 `case _` 拒绝。模型只覆盖终结指令分派，不执行 Wasm。
- `signal.libc_symbols_free`：运行时的汇编桥接和导出表不含 `signal` 与 `sigprocmask`，静态链接时不会截获 libc 调用。成品归档由 cjcj-runtime 的 `build.cj` 检查。
- `signal.handler_*`、`signal.os_action_first`：返回 0 当且仅当处理器已入栈，栈深不超过 64，且系统信号动作已先安装。模型处理持锁后的单次调用，不覆盖并发和移除。
- `page.*`：宿主页大小在 4 KiB 至 64 KiB 之间且为 2 的幂时，对齐后的栈大小是它的整数倍；无效报告使用默认值。大小限制在 2^48 以内，不发生回绕。
- `wait.*`：Windows 等待、macOS 唤醒和 iOS 等待准备阶段的失败都返回负的 errno，Windows 超时返回 `-ETIMEDOUT`。系统调用的返回值是任意整数。
