# 维度 9：错误自愈（Error Recovery）

> 对应课程：14｜错误自愈：上下文感知的 Error Recovery 提示模板注入机制
> 代码：[`context/recovery.py`](../harness/src/tiny_claw/context/recovery.py)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)

## 一句话结论

**工具出错时，在原始报错后面加一句“下一步该怎么做”。只用规则匹配，不调模型，也不自动重试。**

## 为什么需要

原始报错只说“出了什么错”，没说“怎么办”。模型倾向走最省力的路：道歉放弃，或者再猜一个参数重试。比如 edit 匹配失败后，它常常直接编一个新的 `old_text`，而不是先重新读文件。

## 为什么放在引擎里

引擎是工具结果进入上下文的必经之处。在这里加工一次，工具代码和循环流程都不用改。

## 怎么实现

```python
result = self.registry.execute(call)
final_output = result.output
if result.is_error:                                   # 只处理被标记为错误的结果
    final_output = self.recovery.analyze_and_inject(call.name, result.output)
```

`analyze_and_inject` 按“工具名 + 报错关键字”查规则，命中就追加 `[系统救援指南]: 建议`，没命中就原样返回：

| 工具 | 报错 | 建议 |
|---|---|---|
| `edit_file` | 匹配到多处 | 提供更长、更独特的 `old_text` |
| `edit_file` | 找不到 `old_text` | 先用 `read_file` 重新读取，再复制真实文本 |
| `read_file` | 文件不存在 | 先用 `ls` / `find` 确认路径 |
| `write_file` | 没有权限 | 检查路径，或换一个路径 |
| `bash` | 命令不存在、没有权限 | 检查命令名、安装情况或权限 |

## 主要局限

- **bash 的规则基本不会触发**：命令失败（非 0 退出码）被当成正常结果返回，`is_error=False`，走不到这里。
- **依赖报错文案**：工具改一个字，规则就失效。作者也承认这是反模式，生产环境应该用错误码。
- **只看单次报错**：同一个错误反复出现，给的建议都一样。这个问题留给[防死循环](10-system-reminders.md)。

## 学习其他 Agent 时的对比问题

1. 错误是原样返回，还是附带建议？建议写在工具里，还是由单独一层添加？
2. 命令的非 0 退出码、超时算不算错误？
3. 能否提前防错，比如强制“编辑前必须先读过文件”？
