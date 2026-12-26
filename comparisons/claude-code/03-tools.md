# Claude Code × 维度 3：工具系统

> 基准：[`dimensions/03-tools.md`](../../dimensions/03-tools.md)（课程 05–07 讲）
> 源码：本地 `~/dev/claude-code-source-code`，是从 npm 包 `@anthropic-ai/claude-code` **v2.1.88** 解包出来的 TypeScript 源码。下文的 `src/...` 路径都相对这个仓库。
> 注意：这个版本比现在线上的版本旧，部分行为后来变了（下文会标注）。

## 一句话结论

**核心工具和课程一样少（Read / Edit / Write / Bash），但每个工具都是“重工具”：声明式元数据、严格前置校验、读写状态跟踪、权限和 Hook 流水线。工具总数多，靠延迟加载控制上下文开销。Edit 不做模糊匹配，靠“先读后改 + 行号 + 唯一性”在源头保证 old_string 准确。**

## 1. Tool 抽象：从 3 个方法到几十个字段

课程：`name + definition() + execute(args_json) -> str`。

Claude Code（`src/Tool.ts`）的 Tool 接口除了 `name / inputSchema(zod) / prompt() / call()`，还有很多**给 Harness 看的元数据**：

| 字段 | 作用 | 课程对应 |
|---|---|---|
| `isReadOnly(input)` | 按**本次输入**判断是否只读。Bash 会解析命令，`ls` 是只读，`rm` 不是 | 无 |
| `isConcurrencySafe(input)` | 能否和其他工具并行（第 8 讲话题） | 无 |
| `isDestructive(input)` | 是否不可逆 | 无 |
| `validateInput()` | 执行前做业务校验，返回错误码和给模型的提示 | 工具内部抛异常 |
| `checkPermissions()` | 每个工具自己的权限判断 | 第 16 讲的全局 Middleware |
| `shouldDefer / alwaysLoad / searchHint` | 是否延迟加载、给 ToolSearch 用的检索提示 | 无 |
| `maxResultSizeChars` | 结果超过这个长度就**落盘**，只给模型预览 | 工具内部截断 |
| `toAutoClassifierInput()` | 交给 Auto 模式安全分类器审核的内容 | 无 |
| `render*()` 系列 | 终端 UI 渲染 | Reporter |

**设计差异**：课程的工具是“黑盒函数”，Harness 只负责调用。Claude Code 的工具**主动向 Harness 声明自己的性质**，调度器才能据此决定能否并行、要不要问用户、要不要延迟加载。

## 2. 注册：固定列表 + 运行时过滤

`src/tools.ts` 的 `getAllBaseTools()` 是一个静态数组，但每一项都有条件：

- **编译期开关**：`feature('KAIROS')`、`feature('MONITOR_TOOL')` 等，打包时直接删掉没启用的代码。
- **用户类型**：`USER_TYPE === 'ant'` 时才有 REPL、Config 等内部工具。
- **环境探测**：`hasEmbeddedSearchTools()` 为真时**不注册 Glob / Grep**，因为 shell 里的 `find` / `grep` 已经被替换成内嵌的 bfs / ugrep。v2.1.88 只有内部构建这样做；按现在的官方文档，macOS、Linux、WSL 上默认都没有 Glob / Grep 了。
- **权限过滤**：`filterToolsByDenyRules()` 把整体被 deny 的工具**在发给模型前就去掉**，而不是等调用时再拒绝。

> 一个有意思的点：Glob / Grep 被去掉，说明 Claude Code 在“搜索”这件事上也回到了课程“bash 万能”的思路。前提是 shell 里的搜索命令本身够快、够可控。

## 3. 延迟加载：ToolSearch（对应对比问题 8）

`src/tools/ToolSearchTool/prompt.ts` 的 `isDeferredTool()`：

- 工具声明了 `alwaysLoad` → 不延迟。
- **MCP 工具一律延迟加载**。
- ToolSearch 自己永远不延迟，否则模型找不到其他工具。
- 少数“沟通渠道”类工具（Brief、SendUserFile）因为模型第一轮就要用，也不延迟。

`src/utils/toolSearch.ts` 有三种模式：`tst`（总是延迟）、`tst-auto`（工具定义超过上下文的一定比例才延迟，**默认阈值 10%**，可用 `ENABLE_TOOL_SEARCH=auto:N` 调整）、`standard`（不延迟）。

**和课程对比**：课程靠“少放工具”省 token；Claude Code 允许工具很多，但只在首轮放名字，用到时再加载 schema。

## 4. Edit：不做模糊匹配，而是做严格的前置校验（对应第 7 讲）

### 4.1 匹配逻辑

`src/tools/FileEditTool/utils.ts`：

```ts
findActualString(file, old):
  1. file.includes(old)               → 精确匹配
  2. 把弯引号 ‘’“” 统一成直引号后再找 → 找到后返回原文里的实际片段
  否则 null → 报错 "String to replace not found"
```

另外两处**很窄的**输入归一化（`normalizeFileEditInput`，在 `src/utils/api.ts` 里应用到模型输出上）：

- **去 sanitize**：API 会把 `<function_results>`、`\n\nHuman:` 之类的特殊串替换掉，模型只看到 `<fnr>`、`\n\nH:`。所以 old_string 精确匹配失败时，会把这些串还原后再试，并且对 new_string 做同样的替换。
- **new_string 去行尾空白**，但 `.md` / `.mdx` 跳过（Markdown 行尾两个空格表示换行）。

就这些。**没有去缩进匹配，没有 trim 匹配，也没有逐行模糊比较。**

| 课程的容错级别 | Claude Code |
|---|---|
| L1 精确 | ✅ 同样 |
| L2 换行归一 | 读文件时把 CRLF 转成 LF 再匹配，**写回时按原文件的换行风格还原**（`readFileForEdit` 记录 `lineEndings` 和 `encoding`，`writeTextContent` 用原样式写回）。没有课程那种“整个文件变成 LF”的问题 |
| L3 Trim | ❌ 没有 |
| L4 去缩进逐行匹配 | ❌ 没有。只在 prompt 里要求“按 Read 输出中行号后面的内容保留精确缩进” |
| 无 | ✅ 弯引号归一化，并且会把 new_string 里的引号**改回原文的弯引号风格**（`preserveQuoteStyle`） |

**思路差异**：课程替模型猜它想改哪里，所以有“改坏缩进、匹配到行中间”的风险。Claude Code 只修正**模型看不到或打不出来的字符**（被 sanitize 的串、弯引号），其他一律精确匹配；对不上就失败，并告诉模型原因。

### 4.2 validateInput：执行前的一串检查（`FileEditTool.ts`）

按顺序，每项都有 `errorCode`：

| # | 检查 | 失败时告诉模型 |
|---|---|---|
| 0 | 团队记忆文件里不能写入密钥 | 具体原因 |
| 1 | `old_string === new_string` | No changes to make |
| 2 | 路径命中 deny 规则 | 目录被权限设置拒绝 |
| 10 | 文件大于 1 GiB | 文件太大 |
| 4 | 文件不存在 | **Did you mean …?**（推荐相似文件名或 cwd 下的路径） |
| 3 | old_string 为空但文件非空 | 不能“创建”已存在的文件 |
| 5 | `.ipynb` | 请改用 NotebookEdit |
| 6 | **本会话没读过这个文件，或只读了一部分** | Read it first |
| 7 | **读取之后文件被改过**（比较 mtime，Windows 上 mtime 不可靠时再比内容） | 被用户或 linter 改过，请重新读 |
| 8 | 找不到 old_string | 附上 old_string 原文 |
| 9 | 匹配多处且没开 `replace_all` | 给出匹配数和两种解决办法 |
| — | Claude 自己的 settings 文件：模拟编辑后校验结果是否合法 | 具体原因 |

第 6、7 项靠 `readFileState`（一个记录每个文件“读取时间 + 内容 + 是否部分读取”的缓存）实现。**这是课程完全没有的“读写状态机”**：Read 写入状态，Edit / Write 检查状态并在写完后更新。

### 4.3 call()：写入时的保护和副作用

- **原子性**：staleness 检查和写文件之间不能有 `await`，防止并发编辑交错写入（代码注释特别强调了这一点）。
- **文件历史备份**（`fileHistoryTrackEdit`）：支持之后回滚。
- 写完后**通知 LSP**（didChange / didSave），触发诊断；通知 VS Code 插件刷新。
- 按文件路径**动态发现和激活 Skill**（编辑某目录下的文件可能激活对应的 Skill）。
- 返回给模型的只有一句“updated successfully”；如果用户在确认框里改过 diff，会额外告诉模型“用户修改了你的提议”。结构化 patch 只用于 UI 展示。

## 5. Read（对应对比问题 9）

`src/tools/FileReadTool/`：

- 输出带行号（`addLineNumbers`，格式是 `cat -n` 风格）。
- 默认最多读 **2000 行**（`MAX_LINES_TO_READ`），超过 **25000 token** 报错并要求用 offset / limit 分段读（可用环境变量或远程配置调整）。课程是超过 8000 字符直接截断。
- **去重**：同一文件、同一 offset / limit、mtime 没变时，不再返回内容，而是返回 “File unchanged since last read … refer to that instead”，省 token。
- 支持图片（会压缩）、PDF、notebook。
- `maxResultSizeChars: Infinity`：Read 自己控制大小，不走通用的落盘机制。
- 读取后写入 `readFileState`，供 Edit / Write 检查（见 4.2）。

## 6. Bash（对应对比问题 3、5）

| 项目 | 课程 | Claude Code v2.1.88 |
|---|---|---|
| 超时 | 30 秒 | 默认 120 秒，最长 600 秒（`src/utils/timeouts.ts`，可用 `BASH_DEFAULT_TIMEOUT_MS` / `BASH_MAX_TIMEOUT_MS` 改） |
| 输出上限 | 8000 字符，保留开头 | 默认 30000 字符，最多 150000（`BASH_MAX_OUTPUT_LENGTH`）；超长结果**落盘**，给模型一段 2000 字节的预览和文件路径（`src/utils/toolResultStorage.ts`） |
| 后台 | 不支持 | `run_in_background`，完成后通知模型；Assistant 模式下阻塞超过 15 秒的命令会**被自动转到后台** |
| 长时间 sleep | 不管 | 启用 Monitor 时，直接拦截 `sleep N`，提示改用后台运行或 Monitor |
| 只读判断 | 无 | `isReadOnly()` 解析命令（含复合命令、`cd`），只读命令可以免确认、可以并行 |
| 安全 | YOLO | `bashSecurity.ts`、`pathValidation.ts`、`sedValidation.ts`、`destructiveCommandWarning.ts`、`shouldUseSandbox.ts` 等十几个文件做命令级的权限和沙箱判断 |

## 7. 执行流水线（对应对比问题 4、5、6）

`src/services/tools/toolExecution.ts` 的 `checkPermissionsAndCallTool()`，一次工具调用依次经过：

1. **zod schema 校验**（`inputSchema.safeParse`）→ 失败返回 `<tool_use_error>InputValidationError: …</tool_use_error>`，`is_error: true`。课程不按 schema 校验。
2. **`validateInput()`** 业务校验（见 4.2）。
3. **PreToolUse Hooks**（用户配置的外部脚本，可以拦截或修改输入）。
4. **权限判断**：allow / ask / deny 规则 → 工具自己的 `checkPermissions()` → Auto 模式下由分类器审核（Bash 的分类器会**提前并行启动**，减少等待）。
5. **`call()`** 执行。
6. **PostToolUse Hooks**（失败时走 PostToolUseFailure）。
7. 结果超过 `maxResultSizeChars` 就落盘，只给预览。

所有失败都转成 `is_error: true` 的 tool_result 交给模型，这一点和课程的“错误即 Observation”一致。

## 8. 并发（对应第 8 讲）

`src/services/tools/toolOrchestration.ts`：

- `partitionToolCalls()` 把一轮里的多个工具调用按顺序切成批次：**连续的 `isConcurrencySafe` 调用合成一批并行执行**，非安全的调用单独一批串行执行。
- 并发上限默认 10（`CLAUDE_CODE_MAX_TOOL_USE_CONCURRENCY`）。
- 工具可以返回 `contextModifier` 修改后续上下文；并行批次里的修改在批次结束后按顺序应用。

**和课程对比**：课程第 8 讲的代码基于“独立性假设”全部并行，但在思维实验里推荐了“只读并发、涉写串行”，并把它留给读者自己实现。Claude Code 实现的正是这个策略，而且更细：

| | 课程思维实验 | Claude Code |
|---|---|---|
| 分批粒度 | 整批：只要有一个写操作，整批串行 | 按顺序切成多段：连续的只读调用合成一批并行，遇到写操作就单独串行，之后的只读调用再合成新的一批 |
| 只读判断 | 注册时静态声明 `IsReadOnly` | `isConcurrencySafe(input)` **按本次输入判断**。Bash 会解析命令，`ls`、`cat` 能并行，`rm` 不能；输入解析失败时按不安全处理 |
| 并发上限 | 思考题：带缓冲 channel 做信号量 | 默认 10，可配置 |
| 文件竞争 | 讨论了按路径 RWMutex，但指出它解决不了 TOCTOU | 不加路径锁；靠串行执行写操作，加上 Edit 自己的 `readFileState` 检查（读过之后文件被改了就拒绝写入）来防 TOCTOU |

## 总结：两种设计哲学

| | 课程 tiny-claw | Claude Code |
|---|---|---|
| 工具的角色 | 黑盒函数 | 带元数据的“插件”，向调度器声明自己的性质 |
| 容错位置 | 工具内部（模糊匹配） | 工具之前（先读后改、行号、精确匹配、清晰报错） |
| 控制工具数量 | 少放工具 | 延迟加载 |
| 大结果 | 截断 | 落盘 + 预览，模型需要时再读 |
| 安全 | 先 YOLO，后加全局 Middleware | schema 校验 → 业务校验 → Hook → 规则 → 工具自己的权限 → 分类器 → 沙箱 |
| 状态 | 无 | `readFileState` 读写状态机、文件历史、LSP 诊断 |

**值得借鉴回课程实现的几点**（按投入产出比排序）：

1. Edit 写回时保留原文件的换行风格和编码。
2. 去掉 L3 / L4 模糊匹配，或至少在 L4 命中时按原文缩进重新缩进 new_string。
3. 加一个最简单的 `read_state`：没读过不能改，读过之后文件变了要重读。
4. 大输出落盘 + 预览，代替只保留开头的截断。
5. 给工具加 `is_read_only`，为第 8 讲的并发和第 16 讲的审批打基础。
