# 维度 4：交互渠道与 Reporter

> 对应课程：09｜飞书集成：接入飞书机器人的事件流
> 代码：[`engine/reporter.py`](../harness/src/tiny_claw/engine/reporter.py)、[`feishu/bot.py`](../harness/src/tiny_claw/feishu/bot.py)、[`agentops.py`](../harness/src/tiny_claw/agentops.py)

## 一句话结论

**引擎不直接打印过程，而是通知一个 `Reporter`：“我要调用工具了”“工具执行完了”。终端和飞书只是两种不同的 Reporter，所以换一个展示的地方不用改引擎。**

## 为什么需要

前面几讲，引擎用 `print` 把过程打印在终端里。自己在本机用没有问题，但这一讲要让 Agent 在服务器上运行，由大家在飞书群里使用。这时 `print` 的内容只会出现在服务器日志里，群里的人什么都看不到，不知道它是在工作还是卡住了。

最直接的改法是把 `print` 换成“发飞书消息”，但这样终端又不能用了，以后要接钉钉或网页还得再改一遍引擎。问题的根源是：引擎不该关心消息显示在哪里。课程用 Linux 打比方：内核只管运算和调度，显示交给终端设备。

## 怎么实现

### 第一步：把输出抽成接口

一次任务里，用户关心的时刻只有四种，所以接口就是四个回调：

```python
class Reporter(ABC):
    def on_thinking(self): ...                              # 开始思考
    def on_tool_call(self, tool_name, args): ...            # 即将执行工具
    def on_tool_result(self, tool_name, result, is_error): ...
    def on_message(self, content): ...                      # 模型输出了文字
```

引擎在这四个时刻调用回调，怎么显示由具体的 Reporter 决定：`TerminalReporter` 打印到终端，`FeishuReporter` 调用飞书的发消息 API。不需要显示时传 `None` 即可，[Benchmark](14-evaluation.md) 就是这样做的。

这里还有一个细节：**给人看的和给模型看的分开处理**。读一个大文件时，模型需要完整内容，人只想知道“读完了”。所以传给 Reporter 的结果只有前 200 个字符，飞书上更简单，成功时只显示“执行成功”；而放进上下文的结果不受影响。

### 第二步：接入飞书

终端程序是人启动一次，它跑一次。飞书则相反，是用户随时发消息过来，所以要有一个一直运行的 HTTP 服务来接收：

```mermaid
flowchart LR
    U["飞书消息"] -->|"Webhook"| B["FeishuBot<br/>开新线程，立即返回"]
    B --> E["AgentEngine.run()"]
    E -->|"4 个回调"| R["FeishuReporter"]
    R -->|"发消息 API"| U
```

1. **先通过地址验证**。在飞书后台填写服务地址时，飞书会发来一个随机的 `challenge`，服务要原样返回，证明这个地址确实由你控制。地址必须能从公网访问，在自己电脑上测试需要用 ngrok 这类工具转发。
2. **从请求里取出两样东西**：`chat_id`（哪个群）和消息文字。文字藏在一段 JSON 字符串里，形如 `"{\"text\":\"查日志\"}"`，要再解析一次。
3. **收到消息就开一个新线程**。Agent 可能要跑几分钟，而飞书的请求需要尽快得到响应，所以主线程立即返回，任务在后台线程里跑。
4. **按 `chat_id` 取回这个群的对话历史**。第 09 讲时还没有这一步，每条消息都是全新的任务，用户说“在刚才那个文件末尾加一行”，它不知道“刚才”是什么。加入 [Session](06-session-memory.md) 之后才能接着聊。多个群同时使用时怎么互不影响，见[服务端运行](16-agentops.md)。
5. **过程通过 Reporter 发回同一个群**。`FeishuReporter` 创建时就记住了 `chat_id`，每次回调都调用飞书的发消息 API，用户就能看到它正在做什么。发消息需要访问令牌，用应用的 ID 和密钥换取，过期前重复使用。

简化后的代码：

```python
def do_POST(self):                                        # 飞书发来请求
    if body.get("type") == "url_verification":
        return reply({"challenge": body["challenge"]})    # 第 1 步
    message = body["event"]["message"]
    text = json.loads(message["content"])["text"]         # 第 2 步
    bot.handle_event(message["chat_id"], text)            # 第 3 步：开线程，不等结果
    reply({})
```

课程的 Go 版使用飞书官方 SDK，地址验证、签名校验、解密和令牌管理都由它完成；Python 版为了让流程看得见，改成自己解析请求、直接调用 API，并省略了签名校验和解密。

## 主要局限

- **同一工作区没有锁**：群里同时发三条指令，就有三个任务在同一个目录里改文件，可能互相覆盖。
- **不能取消任务，也没有流式输出**：发现它做错了，也只能等它跑完。
- **Python 版没有签名校验**：知道地址的人就能伪造消息，让 Agent 执行命令。实际使用应换成官方 SDK。

## 学习其他 Agent 时的对比问题

1. 引擎和展示层之间是什么接口？事件有多细，是否支持流式？
2. 用户能否中途打断或插话？
3. 同一会话或同一工作区的并发任务怎么处理？
