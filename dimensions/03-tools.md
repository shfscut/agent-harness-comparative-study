# 维度 3：工具系统（Tool Registry 与工具集设计）

> 对应课程：05｜动作延伸：构建强扩展性的 Tool Registry 与分发机制；06｜大道至简：解密 OpenClaw 最简工具集法则与 YOLO 执行哲学；07｜容错艺术：多级模糊匹配的 Edit 工具；08｜并发提效：如何让 Agent 在单轮中并行调用多个互相独立的工具？
> 课程代码：`ch05/…/tools/`、`ch06/…/tools/`；最终版：[`harness/src/tiny_claw/tools/`](../harness/src/tiny_claw/tools)

## 一句话结论

**工具 = `name + definition(JSON Schema) + execute(args_json) -> str`；Registry 是一个字典，负责路由并兜住所有错误。工具集刻意保持最少：只有 read / write / bash，第 7 讲加了带多级模糊匹配的 edit，而且直接执行（YOLO），不做确认。同一轮里的多个工具调用并发执行（第 8 讲），结果按原顺序回填。**

## 3.1 Tool 抽象与 Registry（第 5 讲）

```python
class BaseTool(ABC):
    name: str
    def definition(self) -> ToolDefinition: ...   # 给模型看的：名字、描述、JSON Schema
    def execute(self, args: str) -> str: ...      # 参数是原始 JSON 字符串；失败时抛异常

class Registry:
    _tools: dict[str, BaseTool]
    def register(tool)            # 同名覆盖并打印警告
    def get_available_tools()     # 每轮把所有工具定义交给模型
    def execute(call) -> ToolResult:
        # 找不到工具 → is_error=True 的结果（不抛异常）
        # 工具抛异常 → 捕获后转成 is_error=True 的结果
```

设计要点：

- **出错也不中断循环**：任何错误都转成文本 Observation 交给模型处理，由模型决定下一步。
- **工具自己解析参数**：Registry 不按 schema 做校验，每个工具自己 `json.loads`。
- **工具集固定**：所有工具在启动时注册，每轮全部暴露给模型，没有按需加载或动态工具。
- **扩展点**：最终版加入了 `registry.use(middleware)`，在执行前依次过 Middleware（第 16 讲的高危命令拦截就挂在这里）。

## 3.2 极简工具集与 YOLO 执行（第 6 讲）

| 工具 | 参数 | 行为 | 保护措施 |
|---|---|---|---|
| `read_file` | `path` | 读取整个文件 | 超过 8000 字符只保留开头部分，并附加截断说明 |
| `write_file` | `path, content` | 创建或覆盖整个文件，自动 `mkdir -p` | 无 |
| `bash` | `command` | `bash -c`，cwd 设为工作区，返回 stdout+stderr | 30 秒超时（超时后返回已有输出和警告，不抛异常）；输出超过 8000 字符只保留开头 |

**“大道至简”的思路**：

- 不为每种操作单独做工具（list_dir、grep、git、run_tests……）。**bash 是万能工具**，模型本来就熟悉 shell。
- 工具少，description 占用的 token 就少，模型选错工具的概率也低。这和课程批评的“框架塞给模型几十个工具”正好相反。
- 课程标题指出这套法则来自 OpenClaw。

**“YOLO 执行”的含义（从代码看）**：

- 不弹确认框，没有沙箱，没有命令黑白名单，直接执行。
- 也不限制路径：`os.path.join(work_dir, path)` 在 path 是绝对路径或含 `../` 时会跳出工作区。
- **非 0 退出码不算工具错误**：把 `exit status N` 和输出作为正常 Observation 返回（`is_error=False`），让模型自己阅读报错并修复。超时也是同样的处理。
- 安全问题留到第 16 讲用 Middleware 和人工审批解决，第 6 讲先保证能完成任务。

## 3.3 多级模糊匹配的 Edit 工具（第 7 讲）

> 本节依据最终版代码 [`edit_file.py`](../harness/src/tiny_claw/tools/edit_file.py) 和实测结果整理。

**为什么需要 edit_file**：`write_file` 改一行也要输出整个文件，又贵又容易改坏别处。`edit_file(path, old_text, new_text)` 只做局部的 search/replace。难点在于模型复述 `old_text` 时经常和原文对不上（换行符、首尾空白、缩进），所以课程用**逐级放宽的匹配**来容错。

```python
def fuzzy_replace(content, old, new):
    # L1 精确匹配：恰好 1 处 → 替换；多于 1 处 → 直接报错（要求加上下文）
    # L2 换行符归一化：\r\n → \n 后再精确匹配
    # L3 去掉 old 首尾空白后再匹配
    # L4 逐行 strip 后比较：按行滑动窗口，每行去掉缩进再比较；0 处或多处 → 报错
```

| 级别 | 能容忍的偏差 | 命中后替换的范围 |
|---|---|---|
| L1 精确 | 无 | 原文中的 `old` |
| L2 换行归一 | CRLF 和 LF 不一致 | 归一化后的 `old`（**整个文件改成 LF 写回**） |
| L3 Trim | `old` 首尾多了空行或空格 | 去掉首尾空白后的 `old` 子串 |
| L4 逐行去缩进 | 每行缩进不一致 | 匹配到的**整行**，换成 `new`（原样插入） |

设计要点：

- **唯一性是硬约束**：L1 多处匹配时直接报错，不会继续往下放宽；L4 多处匹配同样报错。报错文本会引导模型“提供更多上下文”，靠第 5 讲的“错误即 Observation”让模型自己重试。
- **从严到宽、命中即停**：越靠前的级别越可信，只有前一级没有匹配到才放宽。
- **全部失败时给出可操作的提示**：“请检查内容和缩进”。

**实测发现的问题**（对比时重点关注）：

| 场景 | 结果 | 问题 |
|---|---|---|
| CRLF 文件走到 L2 | 整个文件的 `\r\n` 都变成了 `\n` | 顺带改掉了整个文件的换行风格，diff 会非常大 |
| L3：`old="  bar "`，原文 `foo_bar = 1` | 变成 `foo_BAZ = 1` | trim 后是纯子串匹配，不看词或行的边界，可能匹配到行中间 |
| L4：缩进写错的 `old`/`new` | `new` 按模型写的缩进原样插入 | **只对 old 做了缩进容错，没有把 new 重新缩进到原文的缩进**，Python 这类对缩进敏感的语言会被改坏 |
| L2/L3 匹配到多处 | 不报错，继续往下一级尝试 | 和 L1 的严格策略不一致（最终仍会在 L4 报错，但报的匹配数来自 L4） |
| `old_text` 为空 | 报“匹配到 N 处” | 报错文字不够直接，没有说明“old_text 不能为空” |

另外：不检查 `old == new`；不要求“先读后改”；不返回 diff 或修改的行号，模型看不到改动结果；成功后也不告诉模型是第几级匹配命中的。

## 3.4 单轮并发执行多个工具（第 8 讲）

> 本节依据课程正文（极客时间第 08 讲）和最终版代码 [`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py) 整理。

**问题**：模型支持 Parallel Tool Calling，一次返回多个 tool_call（比如同时读 4 个文件），但第 2 讲的主循环是 `for` 串行执行，耗时是各工具之和。网络请求类工具（fetch_url）尤其慢。

**课程的核心假设：独立性假设**

- 模型在**同一轮**里发出的多个调用，Harness 一律视为**互不依赖**，直接并行执行。
- 理由：经过 RLHF 的模型知道有先后依赖的操作要分两轮发（先 write_file，拿到结果后再 bash）。
- 模型真的在同一轮里发了有依赖的调用，导致报错，那是模型的规划问题。按第 6 讲的 YOLO + 自纠错思路，错误原样返回，模型下一轮会改成分步执行。

**实现：Fork-Join**

```go
observationMsgs := make([]schema.Message, len(actionResp.ToolCalls)) // 1. 预分配结果切片
var wg sync.WaitGroup
for i, toolCall := range actionResp.ToolCalls {
    wg.Add(1)
    go func(idx int, call schema.ToolCall) {          // 2. 每个调用一个 goroutine，idx/call 作为参数传入
        defer wg.Done()
        result := e.registry.Execute(ctx, call)
        observationMsgs[idx] = Message{...}           // 3. 写自己的下标，不用加锁
    }(i, toolCall)
}
wg.Wait()                                            // 4. Join：等全部完成
contextHistory = append(contextHistory, observationMsgs...) // 5. 按原顺序追加
```

课程强调的三个细节：

1. **闭包变量捕获**：Go 1.22 之前在 for 循环里直接用循环变量，所有 goroutine 都会拿到最后一个值，所以要通过参数传入。
2. **无锁聚合**：预分配切片，每个 goroutine 只写自己的下标，不需要 Mutex。
3. **结果顺序和请求顺序一致**：模型发出 `[A, B]`，期望收到 `[ResultA, ResultB]`。乱序追加可能让模型读错。预分配切片顺带保证了顺序。

耗时从“各工具之和”降到“最慢的那个工具”。

**思维实验：如果同一轮里有数据竞争怎么办？**（课程讨论了，但**代码没有实现**）

场景：小模型在同一轮里对同一个文件既 `edit_file` 又 `read_file`，或者两个 `edit_file` 同时改一个文件。

| 方案 | 做法 | 能解决 | 解决不了 |
|---|---|---|---|
| 按路径加 RWMutex | 分发时解析 `path`，读拿 RLock，写拿 Lock | 同一时刻的读写互斥（单次 I/O 的原子性） | **先读后写**的 TOCTOU（A 读完、写之前被 B 改了）；**先写后读**的 happens-before 顺序依赖 |
| **只读并发、涉写串行** | Harness 检查本批调用：全部只读就并发，有任何写操作就退化为顺序执行 | 绝大多数场景的性能和正确性，复杂度很低 | — |

课程的观点：长任务天然分成**探索阶段**（read / list / grep，彼此独立，适合并发）和**执行阶段**（edit / write / 命令，有依赖，不该并发）。与其在底层用锁修补，不如从源头限制并发的适用范围。

作者在留言区补充：只读属性可以在注册时静态声明（例如给 `ToolDefinition` 加 `IsReadOnly`，read_file 设为 true，write_file / bash 设为 false）；不认识的工具按顺序执行。本讲代码**故意省略**了这个判断，测试用例只用了互不干扰的并发读。

**思考题：并发上限**

模型一次发 50 个网络请求可能触发对方限流。答案是用**带缓冲的 channel 当信号量**：`sem := make(chan struct{}, 5)`，启动 goroutine 前 `sem <- struct{}{}`（满了就阻塞，形成背压），goroutine 结束时 `<-sem` 释放，WaitGroup 的聚合逻辑不变。

**Python 版的对应实现**（`_run_tools_concurrently`）：

- `ThreadPoolExecutor(max_workers=len(calls))`，有几个调用就开几个线程，**同样没有并发上限**。
- 每个任务用 `contextvars.copy_context().run` 提交，这样工具执行的 Trace Span 能挂到当前 Turn 下（第 19 讲的需要）。工作线程不会自动继承调用方的 contextvars。
- 工具是 I/O 密集型，GIL 影响不大。

## 3.5 从代码里能看到的局限（对比时重点关注）

- 截断策略比较粗糙：只保留开头部分。对于日志、测试输出这类关键信息在末尾的内容不友好；也不支持 offset/limit 分段读取。
- `write_file` 只能整文件覆盖：改一行也要输出整个文件，既费 token 又容易出错。这正是第 7 讲引入 `edit_file` 的原因（见 3.3）。
- bash 每次都启动新进程，`cd`、环境变量不会保留到下一次调用；不支持后台进程或长时间运行的服务。
- 截断按 Python 字符数计算（Go 版按字节计算），两种语言的行为略有差异。
- 并发没有“只读并发、涉写串行”的判断，也没有并发上限：同一轮里两个 edit 改同一个文件会有竞争，一次发几十个网络请求也不限流。

## 学习其他 Agent 时的对比问题

1. **工具数量和粒度**：是极简原语（read / write / edit / bash），还是细粒度工具集（glob、grep、ls、web_fetch、todo、git……）？为什么这样取舍？
2. **编辑方式**：整文件重写、search/replace、unified diff / patch（如 `apply_patch`）、按行号编辑？匹配失败时怎么处理（模糊匹配、给出提示）？
3. **Shell 设计**：每次新进程，还是持久化 shell 会话？超时多长？是否支持后台任务？输出如何截断（保留首尾、写入临时文件再让模型分段读）？
4. **执行安全**：YOLO、逐次确认、权限模式（allow/ask/deny 规则），还是沙箱（容器、seatbelt、landlock）？路径会不会被限制在工作区内？
5. **错误语义**：非 0 退出码算错误还是正常输出？`is_error` 有没有传给模型？
6. **参数校验**：是否按 JSON Schema 校验参数？参数无效时返回什么？
7. **工具描述**：description 写得多详细？是否在描述里写使用规范（例如“编辑前必须先读”）？
8. **扩展性**：支持 MCP、插件或自定义工具吗？工具是否按需加载（延迟加载、按需检索），以避免一次给模型太多工具？
9. **读文件**：是否带行号、是否支持 offset/limit、能否读取图片或 PDF、是否记录“已读过”的状态，用来防止盲写？
10. **Edit 容错细节**：模糊匹配有几级？会不会把 `new_text` 重新缩进到原文的缩进？是否保留原文件的换行风格（CRLF）和编码？多处匹配时是报错还是提供 `replace_all`？成功后是否返回 diff 或 snippet 给模型确认？是否要求“先读后改”，或检查文件在读取之后有没有被外部修改？
11. **并发调度**：同一轮多个调用是全部并行、全部串行，还是按工具属性（只读/写）分批？只读属性由谁判断（静态声明，还是按输入动态判断，例如 bash 命令是否只读）？有没有并发上限？结果按请求顺序还是完成顺序返回？
