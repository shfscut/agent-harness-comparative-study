# 维度 4：交互渠道与 Reporter

> 对应课程：09｜飞书集成：接入飞书机器人的事件流（21、22 讲学完后补充）
> 代码：[`engine/reporter.py`](../harness/src/tiny_claw/engine/reporter.py)、[`feishu/bot.py`](../harness/src/tiny_claw/feishu/bot.py)、[`agentops.py`](../harness/src/tiny_claw/agentops.py)
> 来源：依据第 09 讲正文；其中飞书 SDK 接入代码几段没读到，改用 Python 最终版代码对照。

## 一句话结论

**引擎不直接 `print`，而是调用 `Reporter` 接口的 4 个回调。终端和飞书只是两种不同的实现。**

## 为什么需要

引擎部署到服务器后，`print` 只会出现在服务器日志里，飞书用户什么都看不到。把输出抽成接口，换钉钉、Slack、WebUI 只需新写一个 Reporter，引擎不用改。

## 怎么实现

```mermaid
flowchart LR
    U["飞书消息"] -->|"Webhook"| B["FeishuBot<br/>开新线程，立即返回"]
    B --> E["AgentEngine.run()"]
    E -->|"4 个回调"| R["FeishuReporter"]
    R -->|"发消息 API"| U
```

1. **引擎在关键节点调用回调**：

   ```python
   class Reporter(ABC):
       def on_thinking(self): ...                              # 开始思考
       def on_tool_call(self, tool_name, args): ...            # 即将执行工具
       def on_tool_result(self, tool_name, result, is_error): ...
       def on_message(self, content): ...                      # 模型输出了文字
   ```

2. **给人看的和给模型看的分开**：传给 `on_tool_result` 的结果只留前 200 个字符，放进上下文的不受影响。飞书上，工具成功时只显示“执行成功”。
3. **每条消息开一个线程**：Webhook 立即返回，不被长任务阻塞。
4. **按 `chat_id` 取 [Session](06-session-memory.md)**：第 09 讲时每条消息都是全新任务，会“失忆”；最终版已能接着上文聊。

## 主要局限

- **同一工作区没有锁**：多条消息会同时跑多个任务，可能互相覆盖文件。
- **不能取消任务，也没有流式输出**：用户只能等它跑完。
- **Python 版省略了飞书签名校验**：知道地址的人就能伪造消息，让 Agent 执行命令。

## 学习其他 Agent 时的对比问题

1. 引擎和展示层之间是什么接口？事件有多细，是否支持流式？
2. 用户能否中途打断或插话？
3. 同一会话或同一工作区的并发任务怎么处理？
