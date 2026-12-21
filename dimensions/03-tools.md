# 维度 3：工具系统（Tool Registry 与工具集设计）

> 对应课程：05｜动作延伸：构建强扩展性的 Tool Registry 与分发机制；06｜大道至简：解密 OpenClaw 最简工具集法则与 YOLO 执行哲学
> （07 Edit 工具、08 并发执行学完后补充）
> 课程代码：`ch05/…/tools/`、`ch06/…/tools/`；最终版：[`harness/src/tiny_claw/tools/`](../harness/src/tiny_claw/tools)

## 一句话结论

**工具 = `name + definition(JSON Schema) + execute(args_json) -> str`；Registry 是一个字典，负责路由并兜住所有错误。工具集刻意保持最少：只有 read / write / bash（第 7 讲再加 edit），而且直接执行（YOLO），不做确认。**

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

## 3.3 从代码里能看到的局限（对比时重点关注）

- 截断策略比较粗糙：只保留开头部分。对于日志、测试输出这类关键信息在末尾的内容不友好；也不支持 offset/limit 分段读取。
- `write_file` 只能整文件覆盖：改一行也要输出整个文件，既费 token 又容易出错。这正是第 7 讲引入 `edit_file` 的原因。
- bash 每次都启动新进程，`cd`、环境变量不会保留到下一次调用；不支持后台进程或长时间运行的服务。
- 截断按 Python 字符数计算（Go 版按字节计算），两种语言的行为略有差异。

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
