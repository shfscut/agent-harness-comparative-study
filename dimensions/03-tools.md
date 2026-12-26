# 维度 3：工具系统（Tool Registry 与工具集设计）

> 对应课程：05｜Tool Registry 与分发机制；06｜最简工具集与 YOLO 执行；07｜多级模糊匹配的 Edit 工具；08｜单轮并行调用多个工具
> 代码：[`tools/`](../harness/src/tiny_claw/tools)、[`engine/loop.py`](../harness/src/tiny_claw/engine/loop.py)

## 一句话结论

**工具就是“一份说明 + 一个执行函数”，由 Registry 统一分发并接住所有错误。工具只有 read / write / edit / bash 四个，默认直接执行，同一轮的多个调用并发执行。**

## 3.1 Registry：统一分发，错误不外抛（第 5 讲）

**为什么需要**：如果引擎直接认识每个工具，加一个工具就要改一次引擎；工具一抛异常，整个循环也会中断。

**怎么实现**：Registry 是一个“名字 → 工具”的字典，把所有失败都转成文本结果，交给模型自己纠正。

```python
def execute(self, call):
    tool = self._tools.get(call.name)
    if tool is None:
        return ToolResult(call.id, "Error: 系统中不存在…", is_error=True)
    # 这里依次经过 Middleware（第 16 讲）
    try:
        return ToolResult(call.id, tool.execute(call.arguments))
    except Exception as e:
        return ToolResult(call.id, f"Error executing {call.name}: {e}", is_error=True)
```

因为所有调用都经过这里，后来的[安全审批](11-security-approval.md)也挂在这一层。

## 3.2 极简工具集：bash 是万能工具（第 6 讲）

**为什么这样设计**：工具越多，说明占用的 Token 越多，模型也越容易选错。模型本来就熟悉 shell，所以查找、搜索、git、跑测试都交给 `bash`，不单独做工具。

**怎么实现**：

| 工具 | 行为 | 限制 |
|---|---|---|
| `read_file` | 读整个文件 | 超过 8000 字符只保留开头 |
| `write_file` | 创建或覆盖整个文件 | 无 |
| `edit_file` | 局部替换（见 3.3） | `old_text` 必须唯一 |
| `bash` | 每次新开进程执行 `bash -c` | 30 秒超时；成功时的输出超过 8000 字符只保留开头 |

- **YOLO 执行**：工具本身不弹确认，没有沙箱，也不限制路径。
- **命令失败不算工具错误**：非 0 退出码作为正常结果返回（`is_error=False`），让模型读输出自己修。副作用是，[错误自愈](09-error-recovery.md)和[防死循环](10-system-reminders.md)都感知不到命令失败。

## 3.3 Edit：逐级放宽的匹配（第 7 讲）

**为什么需要**：`write_file` 改一行也要输出整个文件，又贵又容易改坏别处。但做局部替换时，模型复述的 `old_text` 常和原文对不上，差在换行、空白或缩进。

**怎么实现**：从严到宽试 4 级，命中唯一一处就替换。

| 级别 | 容忍的偏差 |
|---|---|
| L1 精确匹配 | 无；匹配到多处直接报错 |
| L2 换行归一 | `\r\n` 和 `\n` 不同 |
| L3 去首尾空白 | `old_text` 首尾多了空格或空行 |
| L4 逐行去缩进 | 每行缩进不同 |

**唯一性是底线**：匹配到多处时不猜，最终会报错，要求模型提供更多上下文。

**代价**（实测）：放宽匹配可能改坏文件。

- L4 只对 `old_text` 容错，`new_text` 按模型写的缩进原样插入，会改坏 Python 这类依赖缩进的代码。
- L3 是子串匹配，可能命中一行的中间：用 `" bar "` 能改到 `foo_bar`。
- CRLF 文件只要编辑过一次，整个文件都会变成 LF（Python 版读文件时就已转换，和命中哪一级无关）。

## 3.4 单轮并发：Fork-Join（第 8 讲）

**为什么需要**：模型可以一次发出多个调用，比如同时读 4 个文件。串行执行的耗时是各工具之和，并发后只取决于最慢的那个。

**为什么可以直接并发**：课程采用**独立性假设**，即模型放在同一轮的调用互不依赖，有依赖的会分两轮发。

**怎么实现**：

```python
observation_msgs = [None] * len(calls)          # 预留位置
def run_one(idx, call):
    result = registry.execute(call)
    observation_msgs[idx] = Message(...)        # 各写各的下标，不用加锁
_run_tools_concurrently(run_one, calls)         # 线程池执行，等全部完成
session.append(*observation_msgs)               # 顺序和请求一致
```

**风险**：假设不成立时会出现竞争，例如同一轮里两个 edit 改同一个文件。课程讨论过更稳妥的策略“只读并发、涉写串行”，但代码没有实现，也没有并发上限。

## 主要局限

- **截断只保留开头**：日志和测试输出的关键信息常在末尾。`read_file` 也不支持分段读。
- **bash 不保留状态**：`cd` 和环境变量不会带到下一次调用，也不支持后台任务。
- **不限制路径**：绝对路径或 `../` 可以跳出工作区。

## 学习其他 Agent 时的对比问题

1. 工具是少量基础工具，还是细分的工具集？工具多了怎么控制上下文开销？
2. 编辑文件用什么方式？匹配不上时是放宽匹配，还是报错让模型重读？
3. 同一轮的调用怎么调度？是否区分只读和写入，由谁判断？
