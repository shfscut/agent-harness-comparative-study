# 维度 9：错误自愈（Error Recovery）

> 对应课程：14｜错误自愈：上下文感知的 Error Recovery 提示模板注入机制
> 课程代码：`ch14/py-tiny-claw/src/tiny_claw/context/recovery.py`、`engine/loop.py`；最终版：[`context/recovery.py`](../harness/src/tiny_claw/context/recovery.py)
> 来源说明：依据第 14 讲正文和 ch13 → ch14 的 Python 代码 diff 整理。

## 一句话结论

**工具出错时，`RecoveryManager` 按“工具名 + 报错关键字”匹配已知错误，在原始报错后面追加一段 `[系统救援指南]`，用祈使句告诉模型下一步该调用什么工具（比如“先 read_file 重新读文件再编辑”）。把“陈述性的报错”变成“可执行的行动指南”。纯规则字符串匹配，不调模型，不自动重试。**

## 9.1 要解决的问题：报错“不可操作”

传统框架把工具的原始报错直接作为 ToolResult 丢给模型，模型的反应往往是：

- 机械地道歉然后放弃任务；
- 或者盲目重试，比如连续几次用同样错误的 `old_text` 去 edit。

作者的解释：面对一个报错，模型有很多种可能的应对（放弃、瞎猜、报告用户），没有外力引导时，它倾向走 **最小阻力路径**，比如直接猜一个新的 `old_text`，而不是老老实实先 `read_file` 看最新内容。所以 Harness 要根据工具和错误类型，主动注入带明确倾向的恢复建议，把报错变成触发“标准排障流程”的扳机。

## 9.2 接入位置

```python
result = self.registry.execute(call)
final_output = result.output
if result.is_error:
    final_output = self.recovery.analyze_and_inject(call.name, result.output)
# final_output 同时用于 reporter 展示和写入 session 的 Observation
```

只在 `is_error=True` 时介入；成功结果原样返回。增强后的报错就是 tool_result 本身，不额外加消息。作者强调主循环只多了一处拦截拼接，控制流不变。

## 9.3 规则表（ch14 版本）

| 工具 | 匹配关键字 | 注入的建议 |
|---|---|---|
| edit_file | `在文件中未找到 old_text` / `找不到该代码片段` | old_text 和文件当前内容不一致或缩进不对，先 `read_file` 重新读取再编辑 |
| edit_file | `匹配到了多处` / `提供更多上下文` | old_text 不够具体，增加上下相邻几行保证唯一 |
| read_file / write_file | `no such file or directory` | 不要猜路径，先 `ls -la` 或 `find . -name` |
| read_file / write_file | `permission denied` | 没权限，检查工作区限制或改别的文件 |
| bash | `command not found` | 没装这个命令，想替代命令或先安装 |
| bash | `超时` / `DeadlineExceeded` | 常驻服务（server / watch）请 `nohup ... &` 放后台（呼应第 13 讲 `./server &` 卡死的坑） |
| bash | `syntax error` | 检查引号转义和特殊字符 |

格式：`原始报错 + "\n\n[系统救援指南]: " + 建议`。建议里刻意用“请先使用 XXX 工具”这样的祈使句，作者认为模型对这种系统口吻的指令顺从度明显更高。没匹配上就原样返回。

## 9.4 作者自己指出的取舍：字符串匹配是反模式

为了演示简洁，本讲用 `contains` 匹配报错文本。作者明确说明，在生产环境里 **靠模糊的报错文案做分支控制很脆弱**：工具报错改一个字，自愈就失效。更好的做法：

- 匹配稳定的 POSIX 系统错误（`no such file or directory`、`permission denied`），本讲的 read/write 规则就是这么做的；
- 或者在 Registry 层定义 **领域错误码**（如 `ERR_FILE_NOT_FOUND`、`ERR_EDIT_FUZZY_MATCH_FAILED`），用错误码做 switch，模型也能在上下文里看到错误码。

## 9.5 演示

`workspace/auth.go` 里的 `login` 函数没有注释行，但提示词里给的代码块多了一行 `// 鉴权入口函数`，并要求“直接用 edit_file 替换”。Plan Mode 关闭，专注观察单点纠偏。作者的运行记录：模型第一次 edit 因 old_text 不匹配失败 → 收到救援指南 → 重新 `read_file` → 用真实内容 edit 成功。

## 9.6 延伸讨论（思考题 + 评论区）

- **未知报错怎么办**：规则表覆盖不到的复杂报错（如一长串 `CrashLoopBackOff` 堆栈），作者提出可以在后台调一个便宜的小模型，把长报错翻译成一句可执行建议，再注入给主 Agent。评论区认为延迟和成本可以接受，而且固定业务场景的错误有规律，可以逐步沉淀成 Skill / Playbook。
- **Harness 应该随模型变强做减法**：作者认同，模型自纠错能力变强后，这类手写的规则和提醒可以逐步去掉。

## 9.7 最终版（ch15 起）

规则表重写、收窄：edit_file 两条（多处匹配 / 未找到）；read_file 只管路径不存在；write_file 只管权限；bash 只剩 `command not found` 和 `permission denied`，**去掉了超时和语法错误两条**。

## 9.8 从代码里能看到的局限（对比时重点关注）

- **bash 的规则基本不会触发（Go 和 Python 都是）**：bash 工具遇到非零退出码返回 `"执行报错: exit status N ..."`、超时返回 `"[警告: 命令执行超时...]"`，都是 **正常返回，不报错**，所以 `is_error=False`，`RecoveryManager` 根本不会被调用。“超时”“syntax error”“command not found”几条规则形同虚设，只有参数 JSON 解析失败这类工具内部异常才会走到这里。
- **is_error 没传给模型**：Python 版 Claude Provider 组装 tool_result 时把 `is_error` 写死成 `False`，模型只能从文字里看出这次调用失败了。
- **依赖报错文案**：作者自己也承认，规则和工具代码之间没有共享常量或错误码。
- **规则表写死在 Harness 里**：不能按项目配置，也不能从 Skill / AGENTS.md 扩展。
- **只看单次报错，不看历史**：同一个错连续出现 N 次，注入的建议都一样；“反复失败”留给第 15 讲。
- **工具层没有自我修复**：比如 edit 失败时工具本身可以直接附上文件里最接近的片段（省一次 read_file），这里选择让模型自己去读。

## 学习其他 Agent 时的对比问题

1. **错误怎么回给模型**：原样回传，还是加工（附建议、附上下文片段、截断）？
2. **建议从哪来**：写死的规则、工具自己的报错文案里就带建议、错误码，还是让模型 / 小模型判断？
3. **工具报错的设计**：报错文案本身是否就是“写给模型看的”（原因 + 下一步）？编辑失败时是否返回最接近的候选文本？
4. **命令失败算不算错误**：shell 非零退出码、超时是否标记为 is_error？对后续机制（自愈、死循环检测）有什么影响？
5. **自动重试**：Harness 层有没有对某些错误自动重试（网络、限流、模型 API 错误），和“让模型自己纠正”的工具错误怎么区分？
6. **前置防错**：有没有在工具层就避免常见错误（如“编辑前必须先读过该文件”的强制检查）？
