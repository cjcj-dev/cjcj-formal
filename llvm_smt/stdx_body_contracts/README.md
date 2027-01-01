# stdx 函数体契约

```sh
STDX_ROOT=/path/to/cangjie-stdx python3 llvm_smt/stdx_body_contracts/run.py
STDX_ROOT=/path/to/cangjie-stdx python3 -m pytest -q llvm_smt/stdx_body_contracts
```

`anchors.json` 记录 29 个文件中的 61 个有函数体的符号及其 80 个静态决策点。覆盖引擎使用 `pins.json` 中 `dcdb1b6e` 的行列。独立回放还接受 `4d69c052` 的文件摘要和行号，不混用两版源码。上面的回放命令会校验清单，无需重新生成。

维护者可用 `python3 llvm_smt/stdx_body_contracts/inventory.py SYMBOLS.tsv PINNED_STDX INTEGRATION_STDX` 从外部符号清单重建锚点。输入表须包含 `repo`、`file`、`qualified`、`line`、`column`、`signature`、`branches` 和 `body` 列，仅导入 `body=True` 的行。

每个符号单独求解：`live` 为 SAT 可达样例，`fixed` 为违反不变量的 UNSAT 查询，`neg` 要求变异模型给出 SAT 反例。样例不限制证明域。模型是手工转写的局部性质，文件摘要和签名防止源码漂移，不代表执行过这些函数或证明了所有分支。

| 模块 | 性质与边界 |
|---|---|
| `records.py` | 字段写入和读回、默认值、数组增长及对象生命周期。值或引用以 ID 表示，数组检查任意合法下标，假定分配成功且算术不溢出。`builder`、两条 `implSyntax` 是 C++ 初始化列表，另三条是析构函数；按成员所有权建模。 |
| `native.py` | 时间戳参数槽、加载顺序（最多四个路径）、主映像九个符号、调用转发。旧版时间转换限 64 位 `time_t` 且 FILETIME 正数可表示；新版检查上下界。系统调用和加密实现不展开。 |
| `x509.py` | 时间与状态判断、证书链布局和清理、用途值映射。通配符至多五个标签，名称列表至多三项；规范化、IP 分类和底层验证结果为输入。 |
| `tls.py` | 配置快照、版本区间、I/O 记账、释放顺序、时限和惰性发布。IP 启发式至多八字节；CAS 按合法状态转移及一次竞争建模，假定生产者正常返回，不证明活性。摘要为未解释函数，不假定单射。 |

## 版本差异

固定版的精确 DNS 匹配未排除 IP 字面量，时间转换未保护零值和越界输入，`CJ_TLS_GetAllCipherSuites` 在加载错误时不清理已返回的列表。集成版分别增加拒绝、范围检查及清理。两版的 `Lazy.compute` 在三种可达状态上使用相同发布契约。两版的单项 `freeTlsCipherSuite` 在 `CRYPTO_free` 缺失并抛错时都无法执行后续结构体释放；该路径的可达性取决于动态加载环境。
