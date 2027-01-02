# 解码、词法与语法解析契约

`python3 llvm_smt/ast_decoder_contracts/run.py` 离线检查 `std.ast` 与 `stdx` 的字节解码、词法推进和运算符解析。每项检查先确认场景可达，再要求违反性质的查询返回 UNSAT，并要求负对照给出反例。`scripts/verify_all.py --suite llvm` 包含此步骤。

`snapshot.json` 保存 8 个源文件的摘要与 CHIR 类型种类列表，`snapshot.py` 同时核对模型引用的源码片段。源码变化后须重新审阅模型：

```sh
python3 llvm_smt/ast_decoder_contracts/snapshot.py "$STD" "$STDX"
```

| 参数 | 仓库 | 提交 |
|---|---|---|
| `STD` | cjcj-std | `2af43fa6cf6d9011347d1813a6cc96094850acdf` |
| `STDX` | cjcj-stdx | `8960d75e96304c57fcc6660b4ec4d747607197ce` |

## 证明边界

- 整数：16/32/64 位小端编码往返；长度不足 4 字节时，`getUInt32` 的索引检查拒绝输入。
- CHIR 缓冲区：区间检查不溢出 `Int64`；相对偏移严格向前；字符串终止符、虚表项和字段均在缓冲区内，字段不与虚表重叠；写入端生成的表满足读取端全部条件，单表小于 64 KiB。
- CHIR 类型种类：除 `VOID` 外，格式定义的每个种类都能转换。
- UTF-8：全部多字节标量值往返，截断序列被拒绝。
- 推进：块注释每步前进且不越界；词元拆分与消费使剩余量严格下降。
- 优先级：枚举 5 级运算符、长度不超过 6 的 19531 个序列，与独立文法比较结果；不含赋值、区间和类型运算。

模型为手工转写，不覆盖整个词法器或解析器，也不证明递归深度有界。

## 已知偏差

`[FIND]` 行记录当前源码中的可达反例，不计入证明：

- `unicode-escape-accumulator`：`lex_internal.cj` 在循环结束后才检查 `\u{…}` 的位数，16 位十六进制数字即可使 `Int64` 累加溢出，抛出 `OverflowException`。
- `raw-delimiter-count`：原始字符串的 `#` 超过 65535 个时，`UInt16` 转换抛出 `OverflowException`。
- `chir-void-type`：`deserialize.cj` 拒绝 `VOID` 类型，因此不能读取编译器以 `--emit-chir=opt` 写出的包；`--emit-chir=raw` 的输出可读取。

前两项均未得到文档约定的 `IllegalArgumentException`。源码修复后快照会失配，届时应删除对应条目。
